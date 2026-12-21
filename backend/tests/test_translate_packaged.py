"""Subtitle translation must load in the packaged app, which ships without torch, Stanza and MiniSBD.

Argos Translate imports `stanza` (needs PyTorch) and `minisbd` (AGPL-3.0) at import time only to split
sentences; ClipForge stands in for both and splits caption phrases on punctuation. The import tests run in
a fresh interpreter with those modules blocked, exactly like the PyInstaller build, and never download a model.
"""
import subprocess
import sys
from pathlib import Path

import pytest

from app import ai, argos_compat

BACKEND = Path(__file__).resolve().parents[1]
BLOCK = "import sys\nfor m in ('torch', 'stanza', 'minisbd', 'av'): sys.modules[m] = None\n"


def run(code):
    return subprocess.run([sys.executable, "-c", BLOCK + code], cwd=BACKEND, capture_output=True, text=True, timeout=180)


needs_argos = pytest.mark.skipif(not __import__("importlib").util.find_spec("argostranslate"), reason="Argos Translate not installed")


@needs_argos
def test_argos_loads_without_torch_stanza_or_minisbd():
    r = run("from app import ai\ntr = ai.load_argos()\nprint('OK', tr.__name__)")
    assert r.returncode == 0, r.stderr[-1500:]
    assert "OK argostranslate.translate" in r.stdout


@needs_argos
def test_every_route_splits_captions_on_punctuation():
    r = run("from app import ai\ntr = ai.load_argos()\nprint(tr.MiniSBDSentencizer.__name__, tr.StanzaSentencizer.__name__)")
    assert r.returncode == 0, r.stderr[-1500:]
    assert r.stdout.split() == ["PunctuationSentencizer", "PunctuationSentencizer"]


def test_missing_engine_message_does_not_mention_install_bat_in_the_installed_app():
    code = ("from app import ai\nsys.frozen = True\nsys.modules['argostranslate'] = None\n"
            "try:\n    ai.load_argos()\nexcept RuntimeError as e:\n    print(e)\n")
    r = run(code)
    assert r.returncode == 0, r.stderr[-1500:]
    assert "install.bat" not in r.stdout
    assert "reinstal" in r.stdout.lower()


def test_development_message_still_points_at_install_bat():
    code = ("from app import ai\nsys.modules['argostranslate'] = None\n"
            "try:\n    ai.load_argos()\nexcept RuntimeError as e:\n    print(e)\n")
    r = run(code)
    assert "install.bat" in r.stdout


@pytest.mark.parametrize("text, expected", [
    ("Let's go to the forest.", ["Let's go to the forest."]),
    ("Wow! This is amazing. Right?", ["Wow!", "This is amazing.", "Right?"]),
    ("no punctuation at all", ["no punctuation at all"]),
    ("Version 1.5 is out", ["Version 1.5 is out"]),
    ("", []),
])
def test_split_sentences(text, expected):
    assert argos_compat.split_sentences(text) == expected
    assert argos_compat.PunctuationSentencizer().split_sentences(text) == expected


@pytest.mark.parametrize("source, translated", [
    ("$1,500, okay, okay, okay, okay, okay, okay.", "1.500 dólares, vale, vale, vale, vale, vale."),   # the speaker repeats
    ("We're doing it again, we're doing it again.", "Lo estamos haciendo de nuevo, lo estamos haciendo de nuevo."),
    ("No, no, no, no, no!", "¡No, no, no, no, no!"),
    ("We finally hit $16,000.", "Finalmente ganamos $16.000."),
])
def test_repetition_that_the_speaker_said_is_kept(source, translated):
    assert not ai.translation_looks_broken(source, translated)


@pytest.mark.parametrize("source, translated", [
    ("Vamos a instalar Windows hoy.", "mainstream mainstream mainstream mainstream mainstream"),   # the known Argos loop
    ("Hola a todos.", "Hello everyone everyoneeveryoneeveryoneeveryoneeveryone"),
    ("Sí.", "Yes " + "and then " * 20),
])
def test_model_loops_and_runaway_output_are_rejected(source, translated):
    assert ai.translation_looks_broken(source, translated)
