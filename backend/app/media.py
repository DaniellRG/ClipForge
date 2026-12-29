"""Utilidades de medios: miniaturas, sprite de la línea de tiempo, ondas de audio, escenas."""
import re, subprocess, math, threading, time, uuid
from pathlib import Path
from .config import CACHE, THUMBS
from .ffmpeg_utils import run_capture, run_ffmpeg, check_ffmpeg_result, require_tool

MAX_MEDIA_JOBS = 3  # thumbnails, sprites and waveforms run in request threads: never more than this many FFmpeg processes at once
_MEDIA_SLOTS = threading.BoundedSemaphore(MAX_MEDIA_JOBS)


class MissingSource(FileNotFoundError):
    """The asset's file is no longer on disk (moved or deleted by the user)."""


def with_source(asset, fn, proxy=False):
    """Run a media builder; if it fails and the asset's source file is gone, report that instead of FFmpeg's error."""
    src = (asset.get("proxy_path") if proxy else None) or asset.get("path")
    try:
        return fn()
    except Exception:
        if not src or not Path(src).is_file():
            raise MissingSource("El archivo ya no existe en disco")
        raise


def _publish(tmp, out):
    """Move a finished cache file into place. On Windows the replace fails while another request reads the copy it already
    published for the same asset; that copy is the same result, so keep it."""
    try:
        tmp.replace(out)
    except PermissionError:
        if not out.exists():
            raise
    finally:
        tmp.unlink(missing_ok=True)


def _render_cached(out, args):
    """Render to a temporary name and publish atomically, so a failed FFmpeg run never leaves a cached broken image."""
    tmp = out.with_name(f".{out.stem}.{uuid.uuid4().hex[:8]}.tmp{out.suffix}")
    try:
        with _MEDIA_SLOTS:
            run_ffmpeg(args + [str(tmp)])
        _publish(tmp, out)
    finally:
        tmp.unlink(missing_ok=True)


def thumb(asset, at_s=None):
    out = THUMBS / f"a{asset['id']}.jpg"
    if out.exists():
        return out
    src = asset["proxy_path"] or asset["path"]
    if asset["kind"] == "audio":
        return None
    t = at_s if at_s is not None else min(1.0, (asset["duration_ms"] or 0) / 2000)
    _render_cached(out, ["-ss", f"{t:.2f}", "-i", src, "-frames:v", "1", "-vf", "scale=320:-2"])
    return out


def sprite_step(dur_s):
    return max(1, math.ceil(dur_s / 80))


def sprite(asset, start_s=0, duration_s=None, step_s=None):
    """Tira de fotogramas del tramo de origen que ocupa un clip en la línea de tiempo."""
    asset_dur = (asset["duration_ms"] or 1000) / 1000
    start_s = min(max(0, start_s), asset_dur)
    duration_s = asset_dur - start_s if duration_s is None else duration_s
    duration_s = min(max(0.001, duration_s), max(0.001, asset_dur - start_s))
    start_ms, duration_ms = round(start_s * 1000), max(1, round(duration_s * 1000))
    duration_s = duration_ms / 1000
    step_s = sprite_step(duration_s) if step_s is None else max(0.1, step_s)
    step_ms = max(1, round(max(step_s, duration_s / 80) * 1000))
    step_s = step_ms / 1000
    out = CACHE / f"sprite_v4_{asset['id']}_{start_ms}_{duration_ms}_{step_ms}.jpg"
    if out.exists():
        return out
    n = math.ceil(duration_s / step_s)
    src = asset["path"]
    _render_cached(out, ["-ss", f"{start_s:.3f}", "-t", f"{duration_s:.3f}", "-i", src, "-an", "-vf",
                         f"fps=1/{step_s:.3f},scale=192:108:force_original_aspect_ratio=increase,crop=192:108,tile={n}x1",
                         "-frames:v", "1", "-q:v", "5"])
    return out


def peaks(asset, per_sec=20):
    out = CACHE / f"peaks_{asset['id']}.json"
    if out.exists():
        return out.read_text()
    import json
    import numpy as np
    src = asset["path"]
    with _MEDIA_SLOTS:
        p = run_capture([require_tool("ffmpeg"), "-v", "error", "-i", src, "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], text=False)
    check_ffmpeg_result(p, "generar la forma de onda")
    a = np.frombuffer(p.stdout, dtype=np.int16).astype(np.float32) / 32768.0
    bucket = 8000 // per_sec
    n = len(a) // bucket
    if n == 0:
        data = {"per_sec": per_sec, "peaks": []}
    else:
        m = np.abs(a[: n * bucket]).reshape(n, bucket).max(axis=1)
        m = np.minimum(1.0, m * 1.6)
        data = {"per_sec": per_sec, "peaks": [int(round(float(x) * 99)) for x in m]}
    txt = json.dumps(data)
    tmp = out.with_name(f".{out.name}.{uuid.uuid4().hex[:8]}.tmp")
    tmp.write_text(txt)
    _publish(tmp, out)
    return txt


def scenes(path, threshold=0.32):
    """Instantes (s) donde cambia la escena."""
    p = run_capture([require_tool("ffmpeg"), "-hide_banner", "-nostats", "-i", str(path), "-an", "-vf",
                     f"scale=320:-2,select='gt(scene,{threshold})',showinfo", "-f", "null", "-"])
    check_ffmpeg_result(p, "detectar escenas")
    return [round(float(x), 2) for x in re.findall(r"pts_time:([\d.]+)", p.stderr)]


SWEEP_MAX_AGE_DAYS = 30
SWEEP_MAX_SPRITE_BYTES = 1024 ** 3


def sweep_caches(max_age_days=SWEEP_MAX_AGE_DAYS, max_bytes=SWEEP_MAX_SPRITE_BYTES):
    """Drop sprite and beats cache files nobody asked for in a while, then trim the sprites to a size cap (oldest first).
    A removed file is simply rebuilt on demand. Called once at startup."""
    cutoff = time.time() - max_age_days * 86400
    kept = []
    for pattern, folder in (("sprite_v4_*.jpg", CACHE), ("*.json", CACHE / "beats")):
        try:
            files = list(folder.glob(pattern))
        except OSError:
            continue
        for f in files:
            try:
                st = f.stat()
                if st.st_mtime < cutoff:
                    f.unlink()
                elif folder is CACHE:
                    kept.append((st.st_mtime, st.st_size, f))
            except OSError:
                pass
    total = sum(size for _, size, _ in kept)
    for _, size, f in sorted(kept):
        if total <= max_bytes:
            break
        try:
            f.unlink()
            total -= size
        except OSError:
            pass
