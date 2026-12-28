"""Saved analyses of "AI clips from a link": transcript, title, duration and heatmap per link, language and model,
so asking again (other counts or lengths) skips the audio download and Whisper."""
import hashlib
import json
import os
import uuid

from .config import CACHE

DIR = CACHE / "links"
KEEP = 30           # newest analyses kept; a long VOD's transcript is a few hundred KB
VERSION = 1


def _file(url, language, model):
    key = json.dumps([VERSION, url, language or "", model or ""])
    return DIR / f"{hashlib.sha256(key.encode()).hexdigest()[:32]}.json"


def _rows(value, width):
    return isinstance(value, list) and all(isinstance(r, list) and len(r) == width for r in value)


def load(url, language, model):
    """The saved analysis, or None when there is none or it is unreadable."""
    f = _file(url, language, model)
    try:
        data = json.loads(f.read_text("utf-8"))
    except (OSError, ValueError):
        return None
    if not (isinstance(data, dict) and isinstance(data.get("info"), dict) and isinstance(data.get("duration_ms"), int)
            and data.get("segments") and _rows(data["segments"], 4) and _rows(data.get("words"), 4)):
        return None
    try:
        os.utime(f)     # recently used analyses survive pruning
    except OSError:
        pass
    return data


def save(url, language, model, data):
    DIR.mkdir(parents=True, exist_ok=True)
    f = _file(url, language, model)
    tmp = f.with_name(f"{f.stem}.{uuid.uuid4().hex}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    os.replace(tmp, f)
    files = sorted(DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in files[KEEP:]:
        old.unlink(missing_ok=True)
