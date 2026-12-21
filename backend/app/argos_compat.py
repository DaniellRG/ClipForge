"""Lets Argos Translate run without Stanza and MiniSBD.

Argos imports `stanza` (which needs PyTorch, hundreds of MB) and `minisbd` (AGPL-3.0) at import time,
only to split text into sentences. ClipForge translates short caption phrases, so the packaged app ships
neither: this module registers stand-ins for both imports when they are missing and gives Argos a
punctuation-based sentencizer, used in every run (development included) so results do not depend on
which optional packages happen to be installed.
"""
import importlib.util
import re
import sys
import types

_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")


def split_sentences(text):
    """Split on sentence-ending punctuation followed by whitespace; never returns an empty list for real text."""
    parts = [p.strip() for p in _SENTENCE_END.split(text or "")]
    return [p for p in parts if p] or ([text] if text else [])


class PunctuationSentencizer:
    """Drop-in for Argos' ISentenceBoundaryDetectionModel (only `split_sentences` is called)."""

    def __init__(self, pkg=None):
        self.pkg = pkg

    def split_sentences(self, text):
        return split_sentences(text)

    def __str__(self):
        return "PunctuationSentencizer"


def _unavailable(name):
    def fail(*_args, **_kwargs):
        raise RuntimeError(f"{name} is not bundled with ClipForge Studio; captions are split on punctuation.")
    return fail


def _installed(name):
    if name in sys.modules:
        return sys.modules[name] is not None
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def ensure_stubs():
    """Register stand-ins for `stanza` and `minisbd` unless the real packages are importable."""
    if not _installed("stanza"):
        stanza = types.ModuleType("stanza")
        stanza.Pipeline = _unavailable("Stanza")
        sys.modules["stanza"] = stanza
    if not _installed("minisbd"):
        minisbd = types.ModuleType("minisbd")
        minisbd.SBDetect = _unavailable("MiniSBD")
        minisbd.models = types.SimpleNamespace(cache_dir="", list_models=lambda: [], download_models=_unavailable("MiniSBD"))
        sys.modules["minisbd"] = minisbd


def patch(translate_module, sbd_module=None):
    """Make every Argos translation route use the punctuation sentencizer."""
    for module in (translate_module, sbd_module):
        if module is None:
            continue
        for name in ("MiniSBDSentencizer", "StanzaSentencizer", "SpacySentencizerSmall"):
            if hasattr(module, name):
                setattr(module, name, PunctuationSentencizer)
