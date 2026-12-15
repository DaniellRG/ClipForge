"""Derived media: reversed (S3) and stabilized (S7) copies of a clip's source range, registered as new "processed" assets.
Everything here runs inside a job: FFmpeg calls are cancellable, temp files live in a per-job folder that is always removed."""
import re
import shutil
import uuid
from functools import lru_cache
from pathlib import Path

from . import ingest
from .config import IMPORTS, TEMP
from .ffmpeg_utils import require_tool, run_capture, run_ffmpeg

CHUNK_SECONDS = 5.0                    # longest piece reversed at once
MIN_LAST_CHUNK = 0.5                   # a shorter remainder joins the piece before it
REVERSE_BUFFER_BYTES = 1.4e9           # what the `reverse` filter may hold in RAM (raw yuv420p frames) per piece
STRENGTHS = {                          # (vidstab shakiness, vidstab smoothing in frames, deshake search radius in pixels)
    "suave": (3, 10, 8),
    "normal": (5, 20, 16),
    "fuerte": (8, 40, 32),
}
WORK = TEMP / "derive"


def plan_chunks(start, end, chunk=CHUNK_SECONDS):
    """Consecutive (start, end) pieces of at most `chunk` seconds covering [start, end] exactly. A remainder under 0.5 s joins the previous piece."""
    if not end - start > 1e-6:
        return []
    out, i = [], 0
    while end - (start + i * chunk) > 1e-9:
        out.append((start + i * chunk, min(end, start + (i + 1) * chunk)))
        i += 1
    if len(out) > 1 and out[-1][1] - out[-1][0] < MIN_LAST_CHUNK:
        last = out.pop()
        out[-1] = (out[-1][0], last[1])
    return out


def chunk_seconds(width, height, fps):
    """Piece length that keeps the reverse filter's frame buffer under REVERSE_BUFFER_BYTES: 5 s for HD, shorter for 4K."""
    per_second = max(1, width) * max(1, height) * 1.5 * max(1, fps)
    return min(CHUNK_SECONDS, max(1.0, REVERSE_BUFFER_BYTES / per_second))


def _filters_output():
    return run_capture([require_tool("ffmpeg"), "-hide_banner", "-filters"]).stdout or ""


@lru_cache(maxsize=1)
def vidstab_available():
    """True when this FFmpeg has both vidstab filters (checked once)."""
    try:
        text = _filters_output()
    except Exception:
        return False
    return all(re.search(rf"\b{name}\b", text) for name in ("vidstabdetect", "vidstabtransform"))


def stabilize_filters(strength, vidstab):
    """Filter strings for the stabilizer: [detect, transform] with vidstab (two passes sharing transforms.trf), or [deshake] without it."""
    if strength not in STRENGTHS:
        raise ValueError("Nivel de estabilización desconocido.")
    shakiness, smoothing, radius = STRENGTHS[strength]
    if vidstab:
        return [f"vidstabdetect=shakiness={shakiness}:accuracy=15:result=transforms.trf",
                f"vidstabtransform=input=transforms.trf:smoothing={smoothing}:optzoom=1:zoom=0"]
    return [f"deshake=rx={radius}:ry={radius}:edge=mirror"]


def _stem(a):
    return Path(a.get("name") or "medio").stem


def _workdir():
    work = WORK / uuid.uuid4().hex
    work.mkdir(parents=True, exist_ok=True)
    return work


def reverse_asset(upd, a, start, end):
    """Create a reversed copy of [start, end] of asset `a`. The range is cut in pieces, each piece reversed on its own and the pieces
    joined last-first, so the `reverse` filter never holds more than one piece in memory. Returns {"asset_id": id}."""
    src = Path(a["path"])
    is_video = a["kind"] == "video"
    has_audio = a["kind"] == "audio" or bool(a.get("has_audio"))
    chunks = plan_chunks(start, end, chunk_seconds(a.get("width") or 1920, a.get("height") or 1080, a.get("fps") or 30) if is_video else 60.0)
    if not chunks:
        raise RuntimeError("El tramo a invertir está vacío.")
    work, dest = _workdir(), IMPORTS / f"reverse_{a['id']}_{uuid.uuid4().hex[:8]}{'.mp4' if is_video else '.m4a'}"
    n = len(chunks)
    try:
        for i, (s, e) in enumerate(chunks):
            upd(90 * i / n, f"Invirtiendo el tramo {i + 1} de {n}…")
            part = work / f"p{i}.mkv"
            args = ["-ss", f"{s:.3f}", "-t", f"{e - s:.3f}", "-i", str(src)]
            if is_video:
                args += ["-map", "0:v:0", "-vf", "reverse", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p"]
                if has_audio:
                    args += ["-map", "0:a:0", "-af", "areverse", "-c:a", "pcm_s16le"]
            else:
                args += ["-map", "0:a:0", "-af", "areverse", "-c:a", "pcm_s16le"]
            run_ffmpeg(args + [str(part)], e - s, lambda p, i=i: upd(90 * (i + p) / n))
        upd(90, "Uniendo los tramos…")
        (work / "list.txt").write_text("".join(f"file 'p{i}.mkv'\n" for i in reversed(range(n))), encoding="utf-8")
        join = ["-f", "concat", "-safe", "0", "-i", "list.txt"]
        join += ["-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"] if is_video else ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"]
        run_ffmpeg(join + [str(dest)], cwd=str(work))
        upd(96, "Agregando a la biblioteca…")
        result = ingest.register_asset(f"{_stem(a)} (al revés)", dest, "processed", None, lambda *_: None)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return {"asset_id": result["asset_id"]}


def stabilize_asset(upd, a, start, end, strength):
    """Create a stabilized copy of [start, end] of a video asset: vidstab (detect, then transform) when available, deshake otherwise."""
    filters = stabilize_filters(strength, vidstab_available())
    src, length = Path(a["path"]), end - start
    work, dest = _workdir(), IMPORTS / f"stabilize_{a['id']}_{uuid.uuid4().hex[:8]}.mp4"
    seek = ["-ss", f"{start:.3f}", "-t", f"{length:.3f}", "-i", str(src)]
    encode = ["-map", "0:v:0", "-map", "0:a:0?", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p",
              "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"]
    try:
        if len(filters) == 2:
            upd(0, "Analizando el movimiento…")
            run_ffmpeg(seek + ["-an", "-vf", filters[0], "-f", "null", "-"], length, lambda p: upd(45 * p), cwd=str(work))
            upd(45, "Estabilizando…")
            run_ffmpeg(seek + ["-vf", filters[1]] + encode + [str(dest)], length, lambda p: upd(45 + 50 * p), cwd=str(work))
        else:
            upd(0, "Estabilizando…")
            run_ffmpeg(seek + ["-vf", filters[0]] + encode + [str(dest)], length, lambda p: upd(95 * p), cwd=str(work))
        upd(96, "Agregando a la biblioteca…")
        result = ingest.register_asset(f"{_stem(a)} (estabilizado)", dest, "processed", None, lambda *_: None)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return {"asset_id": result["asset_id"]}


def cleanup_work():
    """Remove job folders left by a previous run that was killed mid-job; called once at startup, before any job."""
    shutil.rmtree(WORK, ignore_errors=True)
