import json, re, shutil, time, uuid
from pathlib import Path
from urllib.parse import urlparse, parse_qs
from .config import CACHE, IMPORTS, PROXIES, THUMBS, TEMP, AUDIO_EXT, IMAGE_EXT
from .db import ex, one, q
from .ffmpeg_utils import probe, run_ffmpeg, ffbin, ensure_path
from .jobs import check_cancelled


YOUTUBE_COOKIE_BROWSERS = frozenset({"brave", "chrome", "chromium", "edge", "firefox", "opera", "safari", "vivaldi", "whale"})


def normalize_youtube_browser(browser):
    if browser in (None, ""):
        return None
    if not isinstance(browser, str) or browser not in YOUTUBE_COOKIE_BROWSERS:
        raise ValueError("Elegí un navegador compatible para usar la sesión de YouTube.")
    return browser


def _youtube_cookie_opts(browser):
    browser = normalize_youtube_browser(browser)
    return {"cookiesfrombrowser": (browser,)} if browser else {}


def _youtube_clip_error(error):
    message = clean_err(error)
    if "sign in to confirm you're not a bot" in message.lower():
        return "YouTube pidió verificar la sesión. Elegí el navegador donde tenés iniciada la sesión e intentá de nuevo."
    return message


def _yt_opts(**extra):
    """YouTube hoy suele exigir un runtime de JavaScript (deno o node)."""
    o = {"quiet": True, "no_warnings": True, "noplaylist": True, "socket_timeout": 30, "retries": 5}
    runtimes = {n: {} for n in ("deno", "node", "bun") if shutil.which(n)}
    if runtimes:
        o["js_runtimes"] = runtimes
        o["remote_components"] = ["ejs:github"]
    ff = ensure_path()
    if ff:
        o["ffmpeg_location"] = str(Path(ff).parent)
    o.update(extra)
    return o


def clean_err(e):
    return re.sub(r"\x1b\[[0-9;]*m", "", str(e)).strip()


def register_asset(name, src, source_type, url, upd):
    """Lee metadatos, crea proxy liviano si hace falta y guarda el medio en la biblioteca."""
    src = Path(src)
    original_src, fixed, proxy_path, aid = src, None, None, None

    def remove_owned(path, roots):
        if not path:
            return
        try:
            candidate = Path(path).resolve()
            if any(candidate.is_relative_to(root.resolve()) for root in roots):
                candidate.unlink(missing_ok=True)
        except (OSError, ValueError):
            pass

    try:
        upd(None, "Leyendo metadatos…")
        info = probe(src)
        kind = "audio" if (info.get("kind") == "audio" or src.suffix.lower() in AUDIO_EXT) else "video"
        if src.suffix.lower() in IMAGE_EXT:
            kind = "image"
            info["duration_ms"] = 5000
        if kind == "video" and not info["duration_ms"]:  # grabaciones del navegador (webm sin duración)
            upd(None, "Reparando el archivo…")
            fixed = IMPORTS / f"{src.stem}_fix_{uuid.uuid4().hex[:8]}.mp4"
            run_ffmpeg(["-i", str(src), "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-c:a", "aac", str(fixed)])
            src = fixed
            info = probe(src)
        aid = ex("""INSERT INTO assets(name,kind,source_type,source_url,path,duration_ms,width,height,fps,has_audio)
                    VALUES(?,?,?,?,?,?,?,?,?,?)""",
                 (name, kind, source_type, url, str(src), info["duration_ms"], info["width"], info["height"],
                  info["fps"], int(info["has_audio"])))
        proxy = None
        if kind == "video":
            simple = (info["vcodec"] == "h264" and info["pix_fmt"] == "yuv420p" and src.suffix.lower() in (".mp4", ".m4v", ".mov")
                      and info["height"] <= 1080)
            if simple:
                proxy = str(src)
            else:
                proxy_path = PROXIES / f"{aid}.mp4"
                upd(None, "Creando vista previa liviana…")
                run_ffmpeg(["-i", str(src), "-map", "0:v:0", "-map", "0:a:0?", "-vf", "scale=-2:min(720\\,ih)",
                            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "26", "-g", "15", "-pix_fmt", "yuv420p",
                            "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(proxy_path)],
                           info["duration_ms"] / 1000, lambda f: upd(10 + f * 90))
                proxy = str(proxy_path)
            ex("UPDATE assets SET proxy_path=? WHERE id=?", (proxy, aid))
        if source_type == "upload" and original_src != src:
            remove_owned(original_src, (IMPORTS,))
        return {"asset_id": aid}
    except Exception:
        if aid:
            try:
                ex("DELETE FROM assets WHERE id=?", (aid,))
            except Exception:
                pass
        remove_owned(proxy_path, (PROXIES,))
        remove_owned(fixed, (IMPORTS,))
        if source_type == "upload":
            remove_owned(original_src, (IMPORTS,))
        raise


def relink_asset(aid, src, upd):
    """Replace a missing asset's source while preserving its library ID and project references."""
    src = Path(src)
    current = one("SELECT * FROM assets WHERE id=?", (aid,))
    if not current:
        raise RuntimeError("El medio ya no existe en la biblioteca.")
    upd(None, "Leyendo el archivo de reemplazo…")
    info = probe(src)
    kind = "audio" if (info.get("kind") == "audio" or src.suffix.lower() in AUDIO_EXT) else "video"
    if src.suffix.lower() in IMAGE_EXT:
        kind = "image"
        info["duration_ms"] = 5000
    if kind != current["kind"]:
        raise RuntimeError("El archivo elegido debe ser del mismo tipo que el medio faltante.")
    if kind == "video" and not info["duration_ms"]:
        raise RuntimeError("No pude leer la duración del video de reemplazo.")
    for row in q("SELECT data FROM projects"):
        project = json.loads(row["data"])
        for clip in project.get("clips", []):
            if clip.get("asset") != aid or clip.get("type") not in ("video", "audio", "image"):
                continue
            needed = float(clip.get("in", 0)) + float(clip.get("dur", 0)) * float(clip.get("speed", 1))
            if needed * 1000 > info["duration_ms"] + 50:
                raise RuntimeError("El reemplazo es más corto que un tramo usado en un proyecto.")
    proxy = None
    if kind == "video":
        simple = (info.get("vcodec") == "h264" and info.get("pix_fmt") == "yuv420p" and src.suffix.lower() in (".mp4", ".m4v", ".mov")
                  and info.get("height", 0) <= 1080)
        if simple:
            proxy = str(src)
        else:
            proxy_path = PROXIES / f"{aid}.mp4"
            upd(None, "Creando vista previa liviana…")
            run_ffmpeg(["-i", str(src), "-map", "0:v:0", "-map", "0:a:0?", "-vf", "scale=-2:min(720\\,ih)",
                        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "26", "-g", "15", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(proxy_path)],
                       info["duration_ms"] / 1000, lambda f: upd(10 + f * 90))
            proxy = str(proxy_path)
    ex("UPDATE assets SET name=?,source_type='upload',source_url=NULL,path=?,proxy_path=?,duration_ms=?,width=?,height=?,fps=?,has_audio=?,transcribed=0,detected_language=NULL WHERE id=?",
       (current["name"], str(src), proxy, info["duration_ms"], info["width"], info["height"], info["fps"], int(info["has_audio"]), aid))
    ex("DELETE FROM words WHERE asset_id=?", (aid,))
    ex("DELETE FROM segments WHERE asset_id=?", (aid,))
    ex("DELETE FROM ai_clips WHERE asset_id=?", (aid,))
    (THUMBS / f"a{aid}.jpg").unlink(missing_ok=True)
    (CACHE / f"peaks_{aid}.json").unlink(missing_ok=True)
    for cached in CACHE.glob(f"sprite_v4_{aid}_*.jpg"):
        cached.unlink(missing_ok=True)
    return {"asset_id": aid}


def yt_info(url):
    import yt_dlp
    with yt_dlp.YoutubeDL(_yt_opts(skip_download=True)) as y:
        i = y.extract_info(url, download=False)
    heights = sorted({f["height"] for f in i.get("formats", []) if f.get("height") and f.get("vcodec") != "none"}, reverse=True)
    return {"title": i.get("title"), "duration": i.get("duration"), "thumbnail": i.get("thumbnail"),
            "uploader": i.get("uploader"), "heights": heights}


def normalize_youtube_url(raw):
    """Accept only direct YouTube video URLs for the temporary clip workflow."""
    if not isinstance(raw, str) or len(raw) > 2048:
        raise ValueError("Pegá un enlace válido de YouTube.")
    parsed = urlparse(raw.strip())
    host = (parsed.hostname or "").lower().removeprefix("www.")
    if parsed.scheme != "https" or host not in {"youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be", "youtube-nocookie.com"}:
        raise ValueError("Solo se admiten enlaces directos de videos de YouTube.")
    video_id = None
    if host == "youtu.be":
        video_id = parsed.path.strip("/").split("/")[0]
    else:
        video_id = parse_qs(parsed.query).get("v", [None])[0]
        if not video_id:
            match = re.match(r"^/(?:embed|shorts|live)/([A-Za-z0-9_-]{11})(?:/|$)", parsed.path)
            video_id = match.group(1) if match else None
    if not video_id or not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        raise ValueError("El enlace no contiene un ID de video de YouTube válido.")
    return f"https://www.youtube.com/watch?v={video_id}"


def _downloaded_file(info, ydl, work_dir, stem):
    possible = [info.get("filepath"), ydl.prepare_filename(info)]
    possible.extend((item or {}).get("filepath") for item in info.get("requested_downloads", []))
    for candidate in possible:
        if candidate and Path(candidate).is_file() and Path(candidate).stat().st_size:
            return Path(candidate)
    files = [p for p in work_dir.glob(f"{stem}.*") if p.is_file() and p.stat().st_size
             and not p.name.endswith((".part", ".ytdl"))]
    return max(files, key=lambda p: p.stat().st_size) if files else None


def yt_download_audio_temp(url, work_dir, upd, progress_start=5, progress_span=55, browser=None):
    """Download only the audio stream into a caller-owned temporary workspace."""
    import yt_dlp
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    def hook(d):
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            if total:
                upd(progress_start + min(1, d.get("downloaded_bytes", 0) / total) * progress_span,
                    "Descargando audio temporal para analizar…")
        elif d.get("status") == "finished":
            upd(progress_start + progress_span, "Preparando el audio para analizar…")

    opts = _yt_opts(format="ba", outtmpl=str(work_dir / "audio.%(ext)s"), progress_hooks=[hook],
                    **_youtube_cookie_opts(browser))
    try:
        with yt_dlp.YoutubeDL(opts) as y:
            info = y.extract_info(url, download=True)
            source = _downloaded_file(info, y, work_dir, "audio")
        if source is None or source.stat().st_size == 0:
            raise RuntimeError("yt-dlp no dejó un archivo de audio utilizable.")
        return info, source
    except Exception as e:
        raise RuntimeError(_youtube_clip_error(e)) from e


def yt_download_ranges(url, ranges, work_dir, upd, progress_start=0, progress_span=100, browser=None, batch_extract=False):
    """Download only requested YouTube video sections into a caller-owned workspace."""
    import yt_dlp
    from yt_dlp.utils import download_range_func
    if not ffbin("ffmpeg"):
        raise RuntimeError("No encuentro FFmpeg. Instalalo con: winget install Gyan.FFmpeg  (y volvé a abrir run.bat).")
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    if batch_extract:
        return _yt_download_ranges_batch(url, ranges, work_dir, upd, progress_start, progress_span, browser)
    outputs, total = [], len(ranges)
    for index, item in enumerate(ranges):
        start, end = item["start_ms"] / 1000, item["end_ms"] / 1000
        section_dir = work_dir / f"range_{index + 1:03d}"
        section_dir.mkdir(parents=True, exist_ok=True)
        base = progress_start + progress_span * index / total
        span = progress_span / total

        def hook(d, b=base, width=span, number=index + 1):
            if d.get("status") == "downloading":
                size = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                if size:
                    fraction = min(1, d.get("downloaded_bytes", 0) / size)
                    upd(b + width * fraction, f"Descargando clip {number} de {total}…")
            elif d.get("status") == "finished":
                upd(b + width * .9, f"Finalizando clip {number} de {total}…")

        opts = _yt_opts(format="bv*+ba/b", outtmpl=str(section_dir / "clip.%(ext)s"),
                        merge_output_format="mp4", download_ranges=download_range_func(None, [(start, end)]),
                        force_keyframes_at_cuts=True, progress_hooks=[hook], **_youtube_cookie_opts(browser))
        try:
            with yt_dlp.YoutubeDL(opts) as y:
                info = y.extract_info(url, download=True)
                clip_path = _downloaded_file(info, y, section_dir, "clip")
            if not clip_path:
                raise RuntimeError("yt-dlp no dejó el archivo del tramo seleccionado.")
            clip_info = probe(clip_path)
            expected_ms = item["end_ms"] - item["start_ms"]
            if clip_info["kind"] != "video" or not clip_info["duration_ms"]:
                raise RuntimeError("No pude leer el clip descargado.")
            if clip_info["duration_ms"] > expected_ms + 3000:
                raise RuntimeError("YouTube devolvió más video del tramo solicitado; no se guardó el archivo.")
            item_result = dict(item)
            item_result["path"] = clip_path
            item_result["info"] = info
            outputs.append(item_result)
        except Exception as e:
            raise RuntimeError(_youtube_clip_error(e)) from e
    return outputs


def _yt_download_ranges_batch(url, ranges, work_dir, upd, progress_start, progress_span, browser):
    """Extract video metadata once for the whole AI batch and keep completed ranges on later failure."""
    import yt_dlp
    work_dir = Path(work_dir) / "ranges"
    work_dir.mkdir(parents=True, exist_ok=True)
    total = len(ranges)
    sections = [{"start_time": item["start_ms"] / 1000, "end_time": item["end_ms"] / 1000,
                 "title": f"clip_{index + 1:03d}", "index": index + 1}
                for index, item in enumerate(ranges)]

    def report_progress(d):
        info = d.get("info_dict") or {}
        number = info.get("section_number")
        if not isinstance(number, int) or not 1 <= number <= total:
            return
        size = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
        fraction = min(1, d.get("downloaded_bytes", 0) / size) if size else 0
        width = progress_span / total
        progress = progress_start + width * (number - 1 + fraction)
        upd(progress, f"Descargando clip {number} de {total}…")

    opts = _yt_opts(format="bv*+ba/b", outtmpl=str(work_dir / "clip_%(section_number)03d.%(ext)s"),
                    merge_output_format="mp4", download_ranges=lambda _info, _ydl: sections,
                    force_keyframes_at_cuts=True, progress_hooks=[report_progress],
                    **_youtube_cookie_opts(browser))
    download_error = None
    try:
        with yt_dlp.YoutubeDL(opts) as y:
            y.extract_info(url, download=True)
    except Exception as error:
        check_cancelled()  # a cancel raised inside a progress hook arrives wrapped by yt-dlp
        download_error = _youtube_clip_error(error)

    outputs = []
    for index, item in enumerate(ranges, 1):
        candidates = [path for path in work_dir.glob(f"clip_{index:03d}.*")
                      if path.is_file() and path.stat().st_size
                      and not path.name.endswith((".part", ".ytdl"))]
        exact = [path for path in candidates if path.stem == f"clip_{index:03d}"]
        clip_path = max(exact or candidates, key=lambda path: path.stat().st_size) if candidates else None
        if not clip_path:
            if download_error is None:
                download_error = f"No se pudo descargar el clip {index} de {total}."
            continue
        try:
            clip_info = probe(clip_path)
            expected_ms = item["end_ms"] - item["start_ms"]
            if clip_info["kind"] != "video" or not clip_info["duration_ms"]:
                raise RuntimeError("No pude leer el clip descargado.")
            if clip_info["duration_ms"] > expected_ms + 3000:
                raise RuntimeError("YouTube devolvió más video del tramo solicitado; no se guardó el archivo.")
        except Exception as error:
            if download_error is None:
                download_error = _youtube_clip_error(error)
            continue
        result = dict(item)
        result["path"] = clip_path
        outputs.append(result)

    if not outputs:
        raise RuntimeError(download_error or "No se pudo descargar ningún clip de YouTube.")
    return outputs, download_error


def register_temporary_asset(name, src, url):
    """Create a hidden DB context so existing transcription and ranking code can run."""
    src = Path(src).resolve()
    if not src.is_relative_to(TEMP.resolve()):
        raise ValueError("El video temporal quedó fuera de la carpeta de trabajos.")
    info = probe(src)
    if info["kind"] not in {"video", "audio"} or not info["duration_ms"]:
        raise RuntimeError("No pude leer la duración del audio temporal.")
    aid = ex("""INSERT INTO assets(name,kind,source_type,source_url,path,duration_ms,width,height,fps,has_audio)
                VALUES(?,?,?,?,?,?,?,?,?,?)""",
             (name, info["kind"], "youtube_clip_temp", url, str(src), info["duration_ms"], info["width"], info["height"],
              info["fps"], 1))
    return aid, info


def cleanup_youtube_clip_temp():
    """Remove abandoned temporary source rows and workspaces after an app restart."""
    root = TEMP.resolve()
    for asset in q("SELECT id,path FROM assets WHERE source_type='youtube_clip_temp'"):
        delete_temporary_asset(asset["id"])
    for folder in TEMP.glob("youtube_clip_*"):
        try:
            if folder.is_dir() and folder.resolve().is_relative_to(root):
                shutil.rmtree(folder, ignore_errors=True)
        except (OSError, ValueError):
            pass
    referenced = set()
    for asset in q("SELECT path FROM assets WHERE path IS NOT NULL"):
        try:
            referenced.add(Path(asset["path"]).resolve())
        except (OSError, ValueError):
            pass
    for output in IMPORTS.glob("youtube_clip_*"):
        try:
            resolved = output.resolve()
            if (output.is_file() and output.suffix.lower() in {".mp4", ".mkv", ".mov", ".webm", ".m4v"}
                    and resolved.is_relative_to(IMPORTS.resolve()) and resolved not in referenced):
                resolved.unlink(missing_ok=True)
        except (OSError, ValueError):
            pass


def delete_temporary_asset(aid):
    """Remove one hidden source context and its generated transcript/suggestions."""
    asset = one("SELECT * FROM assets WHERE id=? AND source_type='youtube_clip_temp'", (aid,))
    if not asset:
        return
    try:
        path = Path(asset["path"]).resolve()
        if path.is_relative_to(TEMP.resolve()):
            path.unlink(missing_ok=True)
    except (OSError, ValueError):
        pass
    for table in ("words", "segments", "ai_clips"):
        ex(f"DELETE FROM {table} WHERE asset_id=?", (aid,))
    ex("DELETE FROM assets WHERE id=?", (aid,))
    (TEMP / f"audio_{aid}.wav").unlink(missing_ok=True)


def yt_download(url, height, upd):
    import yt_dlp
    if not ffbin("ffmpeg"):
        raise RuntimeError("No encuentro FFmpeg. Instalalo con: winget install Gyan.FFmpeg  (y volvé a abrir run.bat).")
    fmt = "bv*+ba/b" if not height or height == "max" else f"bv*[height<={int(height)}]+ba/b[height<={int(height)}]"

    def hook(d):
        if d["status"] == "downloading":
            tot = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            if tot:
                upd(d["downloaded_bytes"] / tot * 75, "Descargando de YouTube…")
        elif d["status"] == "finished":
            upd(None, "Procesando descarga…")

    stem = f"yt_{int(time.time())}_{uuid.uuid4().hex[:6]}"
    opts = _yt_opts(format=fmt, outtmpl=str(IMPORTS / f"{stem}.%(ext)s"),
                    merge_output_format="mp4", progress_hooks=[hook])
    try:
        with yt_dlp.YoutubeDL(opts) as y:
            i = y.extract_info(url, download=True)
            path = (i.get("requested_downloads") or [{}])[0].get("filepath") or y.prepare_filename(i)
    except Exception as e:
        for leftover in IMPORTS.glob(stem + ".*"):  # .part, .ytdl and per-format fragments
            leftover.unlink(missing_ok=True)
        check_cancelled()
        raise RuntimeError(clean_err(e))
    return register_asset(i.get("title") or "YouTube", path, "youtube", url, upd)
