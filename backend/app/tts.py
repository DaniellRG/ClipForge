"""Local voice-over with Piper (https://github.com/OHF-Voice/piper1-gpl).

Piper is GPL-3.0, so it is an optional tool run as a separate process with the venv's Python and never imported
here: the editor works without it, and it can be removed or replaced without touching the rest of the app."""
import importlib.util
import json
import sys
import uuid

from . import ingest
from .config import IMPORTS, STORAGE, TEMP
from .ffmpeg_utils import run_capture

VOICES = STORAGE / "voices"
# id -> (label, approximate download size in MB)
CATALOG = {
    "es_AR-daniela-high": ("Daniela (Argentina)", 114),
    "es_ES-davefx-medium": ("Dave (España)", 63),
    "es_MX-claude-high": ("Claude (México)", 63),
}
MAX_CHARS = 5000


class TTSError(ValueError):
    pass


def piper_available():
    return importlib.util.find_spec("piper_tts") is not None


def installed(voice):
    """Both files present, the model not empty and the config valid JSON (an interrupted download fails this)."""
    model, config = VOICES / f"{voice}.onnx", VOICES / f"{voice}.onnx.json"
    try:
        if not model.is_file() or model.stat().st_size == 0:
            return False
        json.loads(config.read_text(encoding="utf-8"))
        return True
    except (OSError, ValueError):
        return False


def voices():
    return [{"id": v, "label": label, "size_mb": size, "installed": installed(v)} for v, (label, size) in CATALOG.items()]


def _check(cmd_result, fallback):
    if cmd_result.returncode != 0:
        tail = (cmd_result.stderr or "").strip().splitlines()[-1:] or [fallback]
        raise RuntimeError(f"{fallback} ({tail[0][:200]})" if tail[0] != fallback else fallback)


def download(voice, upd):
    if voice not in CATALOG:
        raise TTSError("Esa voz no está en la lista.")
    VOICES.mkdir(parents=True, exist_ok=True)
    upd(None, f"Descargando la voz {CATALOG[voice][0]} (~{CATALOG[voice][1]} MB)…")
    _check(run_capture([sys.executable, "-m", "piper_tts.download_voices", voice, "--download-dir", str(VOICES)]),
           "No pude descargar la voz. Revisá tu conexión a internet.")
    if not installed(voice):
        raise RuntimeError("La descarga de la voz quedó incompleta.")
    return {"voice": voice}


def validate(body):
    """Return (text, voice, speed) or raise TTSError with a message for the user."""
    if not piper_available():
        raise TTSError("Falta Piper, el motor de voz. Instalalo con: .venv\\Scripts\\python -m pip install -r requirements-tts.txt")
    text = body.get("text")
    if not isinstance(text, str) or not text.strip():
        raise TTSError("Escribí el texto que querés escuchar.")
    text = text.strip()
    if len(text) > MAX_CHARS:
        raise TTSError(f"El texto puede tener hasta {MAX_CHARS} caracteres.")
    voice = body.get("voice")
    if not isinstance(voice, str) or voice not in CATALOG:
        raise TTSError("Esa voz no está en la lista.")
    if not installed(voice):
        raise TTSError("Primero descargá esa voz.")
    speed = body.get("speed", 1)
    if isinstance(speed, bool) or not isinstance(speed, (int, float)) or not 0.5 <= speed <= 2:
        raise TTSError("La velocidad debe estar entre 0,5 y 2.")
    return text, voice, float(speed)


def synthesize(text, voice, speed, upd):
    TEMP.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex[:10]
    text_file, dest = TEMP / f"tts_{token}.txt", IMPORTS / f"tts_{token}.wav"
    try:
        # One paragraph: Piper writes one file per input line only with --output-dir.
        text_file.write_text(" ".join(text.split()), encoding="utf-8")
        upd(None, "Generando la voz…")
        _check(run_capture([sys.executable, "-m", "piper_tts", "-m", str(VOICES / f"{voice}.onnx"), "-i", str(text_file),
                            "-f", str(dest), "--length-scale", f"{1 / speed:.4f}"]), "No pude generar la voz.")
        if not dest.is_file():
            raise RuntimeError("No pude generar la voz.")
        name = " ".join(text.split())
        name = "Voz: " + (name if len(name) <= 40 else name[:39].rstrip() + "…")
        return ingest.register_asset(name, dest, "tts", f"tts:{voice}", upd)
    except Exception:
        dest.unlink(missing_ok=True)
        raise
    finally:
        text_file.unlink(missing_ok=True)
