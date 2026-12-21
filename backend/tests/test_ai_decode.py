"""Transcription audio is decoded by the system FFmpeg into a numpy array; PyAV is never needed."""
import subprocess
import sys
import types

import pytest

from app import ai, db
from app.ffmpeg_utils import ffbin

pytestmark = pytest.mark.skipif(not ffbin("ffmpeg"), reason="FFmpeg not installed")


@pytest.fixture
def tone(tmp_path):
    """Half a second of stereo 44.1 kHz sine, so the decoder must downmix and resample."""
    path = tmp_path / "tone.wav"
    subprocess.run([ffbin("ffmpeg"), "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=0.5:sample_rate=44100",
                    "-ac", "2", str(path)], check=True)
    return path


@pytest.fixture
def no_av(monkeypatch):
    """Make `import av` fail like in the packaged app, where PyAV is excluded."""
    monkeypatch.setitem(sys.modules, "av", None)
    monkeypatch.delitem(sys.modules, "faster_whisper", raising=False)
    monkeypatch.delitem(sys.modules, "faster_whisper.audio", raising=False)


def test_decode_audio_returns_16k_mono_float32_array(tone, no_av):
    import numpy as np
    audio = ai.decode_audio(tone)
    assert isinstance(audio, np.ndarray)
    assert audio.dtype == np.float32 and audio.ndim == 1
    assert abs(len(audio) - 8000) <= 160          # 0.5 s at 16 kHz
    assert 0.1 < float(np.abs(audio).max()) <= 1.0  # the tone survived, scaled to [-1, 1]


def test_transcribe_feeds_whisper_an_ffmpeg_decoded_array(tone, no_av, monkeypatch):
    import numpy as np
    seen = {}

    class Info:
        language = "es"

    class WhisperModel:
        def __init__(self, *a, **k):
            pass

        def transcribe(self, audio, **kwargs):
            seen["audio"] = audio
            return iter(()), Info()

    fake = types.ModuleType("faster_whisper")
    fake.WhisperModel = WhisperModel
    monkeypatch.setitem(sys.modules, "faster_whisper", fake)
    aid = db.ex("INSERT INTO assets(name,kind,source_type,path,duration_ms,has_audio) VALUES('t','audio','path',?,500,1)", (str(tone),))

    result = ai.transcribe(aid, lambda *a, **k: None)

    assert result == {"segments": 0, "language": "es"}
    audio = seen["audio"]
    assert isinstance(audio, np.ndarray) and audio.dtype == np.float32 and audio.ndim == 1
    assert abs(len(audio) - 8000) <= 160
    assert getattr(sys.modules.get("av"), "__file__", None) is None  # real PyAV was never imported


def test_stand_in_lets_faster_whisper_import_without_av(no_av):
    from app import av_stub
    av_stub.ensure()
    import av  # noqa: F401  (the stand-in)
    with pytest.raises(RuntimeError):
        av.open("x.wav")
    import importlib.util
    # faster_whisper's own `import av` now succeeds; skip when the package is not installed here.
    try:
        if importlib.util.find_spec("faster_whisper") is not None:
            importlib.import_module("faster_whisper")
    finally:
        for name in [n for n in sys.modules if n == "faster_whisper" or n.startswith("faster_whisper.")]:
            del sys.modules[name]  # do not leave a module bound to the stand-in behind
