"""Whisper stays loaded between jobs instead of being loaded again for every transcription."""
import subprocess
import sys
import types

import pytest

from app import ai, db
from app.ffmpeg_utils import ffbin

pytestmark = pytest.mark.skipif(not ffbin("ffmpeg"), reason="FFmpeg not installed")


@pytest.fixture
def whisper(monkeypatch, tmp_path):
    loads = []

    class Info:
        language = "es"

    class WhisperModel:
        def __init__(self, name, **kwargs):
            loads.append((name, kwargs))

        def transcribe(self, audio, **kwargs):
            return iter(()), Info()

    fake = types.ModuleType("faster_whisper")
    fake.WhisperModel = WhisperModel
    monkeypatch.setitem(sys.modules, "faster_whisper", fake)
    tone = tmp_path / "tone.wav"
    subprocess.run([ffbin("ffmpeg"), "-y", "-v", "error", "-f", "lavfi", "-i", "sine=duration=0.5", str(tone)], check=True)
    aid = db.ex("INSERT INTO assets(name,kind,source_type,path,duration_ms,has_audio) VALUES('t','audio','path',?,500,1)", (str(tone),))
    yield loads, aid
    ai.release_whisper()


def test_second_job_with_the_same_model_does_not_reload_it(whisper):
    loads, aid = whisper
    ai.transcribe(aid, lambda *a, **k: None, model="base")
    ai.transcribe(aid, lambda *a, **k: None, model="base")
    assert len(loads) == 1


def test_model_keeps_the_cpu_int8_settings(whisper):
    loads, aid = whisper
    ai.transcribe(aid, lambda *a, **k: None, model="base")
    assert loads == [("base", {"device": "cpu", "compute_type": "int8"})]


def test_another_model_replaces_the_loaded_one(whisper):
    loads, aid = whisper
    ai.transcribe(aid, lambda *a, **k: None, model="base")
    ai.transcribe(aid, lambda *a, **k: None, model="small")
    ai.transcribe(aid, lambda *a, **k: None, model="small")
    assert [name for name, _ in loads] == ["base", "small"]


def test_idle_model_is_released(whisper):
    loads, aid = whisper
    ai.transcribe(aid, lambda *a, **k: None, model="base")
    ai.release_whisper()
    ai.transcribe(aid, lambda *a, **k: None, model="base")
    assert len(loads) == 2
