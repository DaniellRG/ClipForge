"""Minimal stand-in for PyAV (`av`).

faster-whisper imports `av` at import time, but ClipForge always passes it an already decoded numpy
array (see `ai.decode_audio`), so `av.open` is never reached. The packaged app leaves PyAV out because
its wheel bundles GPL FFmpeg libraries; this stand-in only lets that import succeed.
"""
import importlib.util
import sys
import types

_MESSAGE = "PyAV is not bundled with this build; audio is decoded with the system FFmpeg."


def _open(*_args, **_kwargs):
    raise RuntimeError(_MESSAGE)


def _module_getattr(name):
    if name.startswith("__"):
        raise AttributeError(name)
    raise AttributeError(f"module 'av' (stand-in) has no attribute {name!r}. {_MESSAGE}")


def ensure():
    """Register the stand-in as `av` unless the real PyAV is importable. Safe to call repeatedly."""
    current = sys.modules.get("av")
    if current is not None:
        return
    if "av" not in sys.modules and importlib.util.find_spec("av") is not None:
        return  # real PyAV is installed (development run)
    stand_in = types.ModuleType("av")
    stand_in.open = _open
    stand_in.__getattr__ = _module_getattr
    sys.modules["av"] = stand_in
