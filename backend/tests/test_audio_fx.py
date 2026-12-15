"""Per-clip audio treatments and effects in the export filter graph (S2, S3)."""
import json
from pathlib import Path

from app import timeline_render as tr

ASSET_PATH = str(Path(__file__).resolve())
W, H, FPS = 360, 640, 30
SNAPSHOT = Path(__file__).parent / "snapshots" / "no_audio_fx_build_command.json"


def _assets():
    return {1: {"path": ASSET_PATH, "width": 640, "height": 360, "has_audio": 1, "duration_ms": 20000, "name": "a"},
            2: {"path": ASSET_PATH, "width": 0, "height": 0, "has_audio": 1, "duration_ms": 20000, "name": "m"}}


def _vclip(cid, start, dur, **kw):
    c = {"id": cid, "track": "v1", "type": "video", "asset": 1, "start": start, "dur": dur, "in": 1.0, "speed": 1,
         "x": .5, "y": .5, "scale": 1, "fit": "fill"}
    c.update(kw)
    return c


def _aclip(cid, start, dur, **kw):
    c = {"id": cid, "track": "a1", "type": "audio", "asset": 2, "start": start, "dur": dur, "in": 0.5, "speed": 1, "vol": 1}
    c.update(kw)
    return c


def _proj(clips):
    return {"aspect": "9:16", "fps": FPS, "tracks": [{"id": "v1", "kind": "video"}, {"id": "a1", "kind": "audio"}], "clips": clips}


def _sample():
    return _proj([
        _vclip("v", 0, 4, vol=.7, fadeIn=.3, volKeys=[[0, 1], [2, .5]]),
        _aclip("m", 1, 3, speed=1.5, vol=.8, fadeIn=.5, fadeOut=.5, duck=True),
        _aclip("n", 5, 2, mute=True),
        _aclip("o", 6, 2, speed=.5, vol=1.5),
    ])


def _normalized(inputs, maps, graph):
    return json.loads(json.dumps({"inputs": inputs, "maps": maps, "graph": graph}).replace(
        json.dumps(ASSET_PATH)[1:-1], "ASSET"))


def _build(proj):
    return tr.build_command(proj, _assets(), W, H, FPS)


def test_project_without_audio_fields_matches_snapshot():
    inputs, maps, graph, _w, _d, _a = _build(_sample())
    got = _normalized(inputs, maps, graph)
    if not SNAPSHOT.exists():  # pragma: no cover - snapshot generated once from the pre-change renderer
        SNAPSHOT.write_text(json.dumps(got, indent=1))
    assert got == json.loads(SNAPSHOT.read_text())


# ---------- validation and filter-graph content ----------
import shutil
import subprocess

import pytest


def _graph(**audio):
    clip = _aclip("m", 0, 3, audio=audio)
    return _build(_proj([clip]))[2]


@pytest.mark.parametrize("field,needle", [
    ("normalize", "loudnorm=I=-14:TP=-1.5:LRA=11"),
    ("denoise", "afftdn=nf=-25"),
    ("voice", "highpass=f=80"),
])
def test_each_treatment_is_in_the_filter_graph(field, needle):
    assert needle in _graph(**{field: True})
    assert needle not in _graph(**{field: False})


@pytest.mark.parametrize("effect,needle", [
    ("echo", "aecho="), ("reverb", "aecho=0.8:0.85:23|41|67|103|151"), ("phone", "lowpass=f=3400"),
    ("radio", "asoftclip=type=tanh"), ("deep", "asetrate="), ("high", "asetrate="), ("robot", "afftfilt="),
])
def test_each_effect_is_in_the_filter_graph(effect, needle):
    assert needle in _graph(effect=effect)


def test_effect_none_changes_nothing():
    baseline = _build(_proj([_aclip("m", 0, 3)]))[2]
    assert _graph(effect="none") == baseline


@pytest.mark.parametrize("bad", [
    {"normalize": "yes", "denoise": 1, "voice": [], "effect": "flanger", "amount": "loud", "pitchWithSpeed": "true"},
    {"effect": 5, "amount": float("nan")}, {"effect": None, "amount": True}, {},
])
def test_invalid_values_are_ignored(bad):
    baseline = _build(_proj([_aclip("m", 0, 3, speed=1.5)]))[2]
    assert _build(_proj([_aclip("m", 0, 3, speed=1.5, audio=bad)]))[2] == baseline


@pytest.mark.parametrize("bad", ["x", 7, [], None])
def test_non_dict_audio_is_ignored(bad):
    baseline = _build(_proj([_aclip("m", 0, 3)]))[2]
    assert _build(_proj([_aclip("m", 0, 3, audio=bad)]))[2] == baseline


def test_amount_is_clamped_and_changes_the_effect():
    low, high, huge = _graph(effect="echo", amount=0), _graph(effect="echo", amount=1), _graph(effect="echo", amount=50)
    assert low != high and huge == high


def test_pitch_with_speed_uses_asetrate_instead_of_atempo():
    plain = _build(_proj([_aclip("m", 0, 3, speed=1.5)]))[2]
    tape = _build(_proj([_aclip("m", 0, 3, speed=1.5, audio={"pitchWithSpeed": True})]))[2]
    assert "atempo=1.5000" in plain and "asetrate" not in plain
    assert "asetrate=72000.0" in tape and "atempo" not in tape


def test_pitch_with_speed_is_a_noop_at_normal_speed():
    assert _build(_proj([_aclip("m", 0, 3, audio={"pitchWithSpeed": True})]))[2] == _build(_proj([_aclip("m", 0, 3)]))[2]


def test_fx_keep_the_clip_length_pin_and_volume_after():
    graph = _graph(denoise=True, effect="echo")
    assert graph.index("afftdn") < graph.index("aecho") and graph.count("atrim=duration=3.000") == 2


# ---------- real FFmpeg ----------
needs_ffmpeg = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg not available")


def _probe_audio_duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=duration",
                          "-of", "default=nw=1:nk=1", str(path)], capture_output=True, text=True, check=True).stdout.strip()
    return float(out)


@pytest.fixture(scope="module")
def tone(tmp_path_factory):
    path = tmp_path_factory.mktemp("tone") / "tone.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=f=220:d=4", "-f", "lavfi", "-i", "sine=f=880:d=4",
                    "-filter_complex", "[0][1]amix=inputs=2,aformat=channel_layouts=stereo", str(path)], check=True)
    return path


CASES = [{"normalize": True}, {"denoise": True}, {"voice": True}, {"effect": "echo"}, {"effect": "reverb"},
         {"effect": "phone"}, {"effect": "radio"}, {"effect": "deep"}, {"effect": "high"}, {"effect": "robot"},
         {"effect": "high", "denoise": True, "voice": True, "normalize": True}]


@needs_ffmpeg
@pytest.mark.parametrize("audio", CASES, ids=lambda a: "+".join(f"{k}" if v is True else str(v) for k, v in a.items()))
def test_real_render_keeps_duration(tone, tmp_path, audio):
    assets = {2: {"path": str(tone), "width": 0, "height": 0, "has_audio": 1, "duration_ms": 4000, "name": "tone"}}
    proj = _proj([_aclip("m", 0, 2, audio=audio)])
    out = tmp_path / "out.mp4"
    tr.render_project(proj, assets, {"resolution": "240", "fps": 10, "quality": "ligera"}, lambda *_: None, out)
    assert abs(_probe_audio_duration(out) - 2.0) < 0.1


@needs_ffmpeg
def test_real_render_pitch_with_speed(tone, tmp_path):
    assets = {2: {"path": str(tone), "width": 0, "height": 0, "has_audio": 1, "duration_ms": 4000, "name": "tone"}}
    proj = _proj([_aclip("m", 0, 2, speed=2, audio={"pitchWithSpeed": True})])
    out = tmp_path / "out.mp4"
    tr.render_project(proj, assets, {"resolution": "240", "fps": 10, "quality": "ligera"}, lambda *_: None, out)
    assert abs(_probe_audio_duration(out) - 2.0) < 0.1
