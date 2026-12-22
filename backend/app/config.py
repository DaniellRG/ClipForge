import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# Los datos van FUERA de OneDrive a propósito (GBs de video).
STORAGE = Path(os.getenv("CLIPFORGE_STORAGE", Path.home() / "ClipForgeStudioData"))
DB_PATH = STORAGE / "db" / "app.db"
IMPORTS = STORAGE / "imports"
PROXIES = STORAGE / "proxies"
EXPORTS = STORAGE / "exports"
TEMP = STORAGE / "temp"
THUMBS = STORAGE / "thumbs"
CACHE = STORAGE / "cache"
ALLOWED_EXT = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac",
               ".png", ".jpg", ".jpeg", ".webp", ".gif"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "base")  # tiny, base, small, medium


def ensure_dirs():
    for d in (DB_PATH.parent, IMPORTS, PROXIES, EXPORTS, TEMP, THUMBS, CACHE):
        d.mkdir(parents=True, exist_ok=True)
