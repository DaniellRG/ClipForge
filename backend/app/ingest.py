import json, re, secrets, shutil, threading, time, uuid
from pathlib import Path
from urllib.parse import urlparse, parse_qs, urljoin
from .config import CACHE, IMPORTS, PROXIES, THUMBS, TEMP, AUDIO_EXT, IMAGE_EXT
from .db import ex, one, q
import subprocess
from .ffmpeg_utils import NOWIN, probe, require_tool, run_ffmpeg, ffbin, ensure_path
from .jobs import check_cancelled, current_event, _CURRENT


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


PLATFORM_LABELS = {"youtube": "YouTube", "twitch": "Twitch", "kick": "Kick"}
PLATFORM_FALLBACK_TITLES = {"youtube": "Video de YouTube", "twitch": "Video de Twitch", "kick": "VOD de Kick"}


BROWSER_LABELS = {"chrome": "Google Chrome", "edge": "Microsoft Edge"}
# What yt-dlp says when it cannot read the cookies of the browser the user chose.
_COOKIE_READ_ERRORS = ("cookie database", "cookies database", "failed to load cookies", "decrypt with dpapi")


_GONE_ERRORS = ("video unavailable", "video is unavailable", "this video has been removed", "video does not exist")
_NETWORK_ERRORS = ("failed to resolve", "getaddrinfo", "name resolution", "network is unreachable", "connection refused", "timed out")


def link_problem(error, platform="youtube", browser=None, session_choice=True):
    """Spanish explanation for the usual errors of yt-dlp, or None for any other one.
    `session_choice` is False where the window has no session selector (the full YouTube download)."""
    message = clean_err(error).lower()
    label = BROWSER_LABELS.get(browser, (browser or "").capitalize())
    if browser and any(text in message for text in _COOKIE_READ_ERRORS):
        other = "otro navegador" if browser == "firefox" else "otro navegador (Firefox suele funcionar)"
        return f"No pude leer la sesión de {label}. Cerrá ese navegador e intentá de nuevo, o elegí {other} en «Sesión»."
    # Matched without the apostrophe of "you're": YouTube writes it curly. yt-dlp adds "--cookies" to every login error.
    if "sign in to confirm" not in message and "--cookies" not in message:
        if any(text in message for text in _GONE_ERRORS):
            return "El video no existe, es privado o ya fue retirado."
        if any(text in message for text in _NETWORK_ERRORS):
            return f"No pude conectar con {PLATFORM_LABELS[platform]}. Revisá tu conexión a internet e intentá de nuevo."
        if "http error 429" in message:
            return f"{PLATFORM_LABELS[platform]} está limitando los pedidos. Esperá unos minutos e intentá de nuevo."
        return None
    if platform != "youtube":
        return f"{PLATFORM_LABELS[platform]} pide iniciar sesión para ver este video, así que no se puede usar acá."
    if not session_choice:
        return "YouTube pide una sesión iniciada para este video. Usá «Clips desde enlace», donde podés elegir tu navegador en «Sesión»."
    if browser:
        return f"YouTube no aceptó la sesión de {label}. Entrá a YouTube con tu cuenta en ese navegador, o elegí otro navegador en «Sesión»."
    return "YouTube pide una sesión iniciada para este video. Elegí en «Sesión» el navegador donde usás YouTube e intentá de nuevo."


class LinkProblem(RuntimeError):
    """A link error already explained to the user in full."""


def link_error(error, platform="youtube", browser=None, session_choice=True):
    """The exception to raise for a yt-dlp failure."""
    if isinstance(error, LinkProblem):
        return error
    problem = link_problem(error, platform, browser, session_choice)
    return LinkProblem(problem) if problem else RuntimeError(clean_err(error))


def _yt_opts(youtube=True, **extra):
    """YouTube hoy suele exigir un runtime de JavaScript (deno o node)."""
    o = {"quiet": True, "no_warnings": True, "noplaylist": True, "socket_timeout": 30, "retries": 5}
    runtimes = {n: {} for n in ("deno", "node", "bun") if shutil.which(n)} if youtube else {}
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


def is_animated_webp_bytes(head):
    """True when the WebP header (RIFF + VP8X extended chunk) has the animation flag set."""
    return len(head) >= 21 and head[:4] == b"RIFF" and head[8:16] == b"WEBPVP8X" and bool(head[20] & 0x02)


def _is_animated_webp(path):
    try:
        with open(path, "rb") as f:
            return is_animated_webp_bytes(f.read(32))
    except OSError:
        return False


def _packet_count(path):
    """Number of video packets (frames) of a GIF/WebP, or None when ffprobe cannot read it."""
    try:
        p = subprocess.run([require_tool("ffprobe"), "-v", "error", "-count_packets", "-select_streams", "v:0",
                            "-show_entries", "stream=nb_read_packets", "-of", "default=nw=1:nk=1", str(path)],
                           capture_output=True, text=True, creationflags=NOWIN, timeout=60)
        return int(p.stdout.strip()) if p.returncode == 0 and p.stdout.strip().isdigit() else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def _normalize_animated(src, upd):
    """Animated GIF/WebP -> (new path, True): a silent VP9 .webm with alpha, which the editor treats as a looping
    video. A single-frame GIF becomes a PNG still. Anything else (static WebP, unreadable animated WebP) is
    returned unchanged as (src, False) so the existing image path handles it."""
    suffix = src.suffix.lower()
    if suffix not in (".gif", ".webp") or (suffix == ".webp" and not _is_animated_webp(src)):
        return src, False
    frames = _packet_count(src)
    if frames and frames > 1:
        upd(None, "Convirtiendo la animación…")
        out = IMPORTS / f"{src.stem}_anim_{uuid.uuid4().hex[:8]}.webm"
        try:
            run_ffmpeg(["-i", str(src), "-an", "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuva420p",
                        "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-b:v", "0", "-crf", "30", "-auto-alt-ref", "0",
                        "-deadline", "good", "-cpu-used", "5", "-row-mt", "1", str(out)])
        except Exception:
            out.unlink(missing_ok=True)
            raise
        return out, True
    if suffix == ".gif":
        out = IMPORTS / f"{src.stem}_still_{uuid.uuid4().hex[:8]}.png"
        try:
            run_ffmpeg(["-i", str(src), "-frames:v", "1", str(out)])
        except Exception:
            out.unlink(missing_ok=True)
            raise
        return out, False
    return src, False


def register_asset(name, src, source_type, url, upd):
    """Lee metadatos, crea proxy liviano si hace falta y guarda el medio en la biblioteca."""
    src = Path(src)
    original_src, fixed, proxy_path, aid = src, None, None, None
    animated = False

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
        converted, animated = _normalize_animated(src, upd)
        if converted != src:
            src = fixed = converted    # owned by this import: removed again if anything below fails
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
            if animated:    # the converted .webm is already light and keeps its alpha for the preview
                proxy = str(src)
            elif simple:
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


def _info_summary(i):
    heights = sorted({f["height"] for f in i.get("formats", []) if f.get("height") and f.get("vcodec") != "none"}, reverse=True)
    return {"title": i.get("title"), "duration": i.get("duration"), "thumbnail": i.get("thumbnail"),
            "uploader": i.get("uploader"), "heights": heights}


def _info_opts(platform, browser):
    youtube = platform == "youtube"
    return _yt_opts(youtube=youtube, skip_download=True, **(_youtube_cookie_opts(browser) if youtube else {}))


def yt_info(url, platform="youtube", browser=None):
    import yt_dlp
    with yt_dlp.YoutubeDL(_info_opts(platform, browser)) as y:
        i = y.extract_info(url, download=False)
    return _info_summary(i)


def yt_clip_info(url, platform, browser=None):
    """Info for a clip source plus, for Twitch/Kick, the lowest-quality HLS playlist URL used for the preview.
    The browser session is read for YouTube only, the same way the clip downloads do."""
    import yt_dlp
    try:
        with yt_dlp.YoutubeDL(_info_opts(platform, browser)) as y:
            i = y.extract_info(url, download=False)
    except ImportError:
        raise
    except Exception as e:
        raise link_error(e, platform, browser) from e
    info = _info_summary(i)
    info["platform"] = platform
    source = None
    if platform != "youtube":
        hls = [f for f in i.get("formats", []) if f.get("protocol") in ("m3u8_native", "m3u8") and f.get("height")
               and f.get("vcodec") != "none" and isinstance(f.get("url"), str)]
        if hls:
            source = min(hls, key=lambda f: f["height"])["url"]
    return info, source


CLIP_LINK_MESSAGE = ("Pegá un enlace de un video de YouTube, de un VOD de Twitch (twitch.tv/videos/…) "
                     "o de Kick (kick.com/canal/videos/…).")
_TWITCH_HOSTS = {"twitch.tv", "www.twitch.tv", "m.twitch.tv"}
_KICK_HOSTS = {"kick.com", "www.kick.com"}
_YOUTUBE_HOSTS = {"youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be", "youtube-nocookie.com"}
_TWITCH_PATH = re.compile(r"/videos/([0-9]{1,20})/?")
_KICK_PATH = re.compile(r"/([A-Za-z0-9_-]{1,40})/videos/([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})/?")


def normalize_clip_url(raw):
    """Strict allow-list for the clips-from-link dialog. Returns (platform, canonical_url);
    the raw string is never handed to yt-dlp."""
    if not isinstance(raw, str) or len(raw) > 2048:
        raise ValueError(CLIP_LINK_MESSAGE)
    try:
        parsed = urlparse(raw.strip())
        host = (parsed.hostname or "").lower()
        port = parsed.port
    except ValueError:
        raise ValueError(CLIP_LINK_MESSAGE)
    if parsed.scheme != "https" or port is not None or parsed.username is not None or parsed.password is not None:
        raise ValueError(CLIP_LINK_MESSAGE)
    if host in _TWITCH_HOSTS:
        m = _TWITCH_PATH.fullmatch(parsed.path)
        if not m:
            raise ValueError(CLIP_LINK_MESSAGE)
        return "twitch", f"https://www.twitch.tv/videos/{m.group(1)}"
    if host in _KICK_HOSTS:
        m = _KICK_PATH.fullmatch(parsed.path)
        if not m:
            raise ValueError(CLIP_LINK_MESSAGE)
        return "kick", f"https://kick.com/{m.group(1)}/videos/{m.group(2).lower()}"
    if host.removeprefix("www.") in _YOUTUBE_HOSTS:
        return "youtube", normalize_youtube_url(raw)
    raise ValueError(CLIP_LINK_MESSAGE)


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


def yt_download_audio_temp(url, work_dir, upd, progress_start=5, progress_span=55, browser=None, platform="youtube"):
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

    # Kick has no audio-only rendition: fall back to the lowest-quality stream. YouTube keeps "ba": the smaller
    # "ba[abr<=64]/wa" selector of 1.0.8 made real AI jobs fail at once with HTTP 400.
    opts = _yt_opts(youtube=platform == "youtube", format="ba" if platform == "youtube" else "ba/worst",
                    outtmpl=str(work_dir / "audio.%(ext)s"), progress_hooks=[hook],
                    **(_youtube_cookie_opts(browser) if platform == "youtube" else {}))
    try:
        with yt_dlp.YoutubeDL(opts) as y:
            result = y.extract_info(url, download=True)
            source = _downloaded_file(result, y, work_dir, "audio")
        if source is None or source.stat().st_size == 0:
            raise RuntimeError("yt-dlp no dejó un archivo de audio utilizable.")
        return result, source
    except Exception as e:
        raise link_error(e, platform, browser) from e


RANGE_DOWNLOAD_WORKERS = 2  # manual sections downloaded at once (each one is a separate yt-dlp + FFmpeg run)
EXACT_CUT_SLACK_MS = 3000
# Every downloaded section becomes a standalone asset (register_asset), so the file itself is what the user edits:
# no in/out point could hide extra lead-in. Sections therefore keep `force_keyframes_at_cuts=True` (frame-accurate).
# A stream-copy cut would skip that re-encode but start up to a GOP (several seconds) early, which users notice.


def yt_download_ranges(url, ranges, work_dir, upd, progress_start=0, progress_span=100, browser=None, batch_extract=False,
                       platform="youtube"):
    """Download only requested YouTube video sections into a caller-owned workspace. Every download runs its own
    extraction right before it starts, so signed media URLs are always fresh."""
    import yt_dlp
    from yt_dlp.utils import download_range_func
    if not ffbin("ffmpeg"):
        raise RuntimeError("No encuentro FFmpeg. Instalalo con: winget install Gyan.FFmpeg  (y volvé a abrir run.bat).")
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    if batch_extract:
        return _yt_download_ranges_batch(url, ranges, work_dir, upd, progress_start, progress_span, browser, platform)
    total = len(ranges)
    fractions, lock, cancel_event = [0.0] * total, threading.Lock(), current_event()

    def report(index, fraction, message):
        with lock:
            fractions[index] = max(fractions[index], fraction)
            upd(progress_start + progress_span * sum(fractions) / total, message)

    def download_one(index, item):
        previous = getattr(_CURRENT, "event", None)
        _CURRENT.event = cancel_event  # cancellation checkpoints are per thread: let this worker see the job's event
        start, end = item["start_ms"] / 1000, item["end_ms"] / 1000
        section_dir = work_dir / f"range_{index + 1:03d}"
        section_dir.mkdir(parents=True, exist_ok=True)
        number = index + 1

        def hook(d):
            if d.get("status") == "downloading":
                size = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                if size:
                    report(index, min(1, d.get("downloaded_bytes", 0) / size), f"Descargando clip {number} de {total}…")
            elif d.get("status") == "finished":
                report(index, .9, f"Finalizando clip {number} de {total}…")

        opts = _yt_opts(youtube=platform == "youtube", format="bv*+ba/b", outtmpl=str(section_dir / "clip.%(ext)s"),
                        merge_output_format="mp4", download_ranges=download_range_func(None, [(start, end)]),
                        force_keyframes_at_cuts=True, progress_hooks=[hook],
                        **(_youtube_cookie_opts(browser) if platform == "youtube" else {}))
        try:
            for attempt in range(1, LINK_ATTEMPTS + 1):
                try:
                    with yt_dlp.YoutubeDL(opts) as y:
                        result = y.extract_info(url, download=True)
                        clip_path = _downloaded_file(result, y, section_dir, "clip")
                    break
                except Exception as error:
                    check_cancelled()
                    if not _refused(error):
                        raise
                    if attempt == LINK_ATTEMPTS:
                        raise LinkProblem(_refused_message(platform)) from error
                    _wait_before_retry(attempt)
            if not clip_path:
                raise RuntimeError("yt-dlp no dejó el archivo del tramo seleccionado.")
            clip_info = probe(clip_path)
            expected_ms = item["end_ms"] - item["start_ms"]
            if clip_info["kind"] != "video" or not clip_info["duration_ms"]:
                raise RuntimeError("No pude leer el clip descargado.")
            if clip_info["duration_ms"] > expected_ms + EXACT_CUT_SLACK_MS:
                raise RuntimeError(f"{PLATFORM_LABELS[platform]} devolvió más video del tramo solicitado; no se guardó el archivo.")
            item_result = dict(item)
            item_result["path"] = clip_path
            item_result["info"] = result
            return item_result
        except Exception as e:
            raise link_error(e, platform, browser) from e
        finally:
            _CURRENT.event = previous

    if total <= 1:
        return [download_one(index, item) for index, item in enumerate(ranges)]
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=min(RANGE_DOWNLOAD_WORKERS, total)) as pool:
        futures = [pool.submit(download_one, index, item) for index, item in enumerate(ranges)]
        outputs, failure = [], None
        for future in futures:  # results keep the order of `ranges`
            try:
                outputs.append(future.result())
            except Exception as error:
                failure = failure or error
                for pending in futures:
                    pending.cancel()  # sections not started yet are skipped; running ones finish on their own
    check_cancelled()  # a cancel raised inside a progress hook arrives wrapped by yt-dlp
    if failure is not None:
        raise failure
    return outputs


# YouTube's CDN refuses (HTTP 403) some media URLs it has just signed; a new extraction gets others that work.
LINK_ATTEMPTS = 4
LINK_RETRY_WAIT_S = 2


def _refused(error):
    """A refused media URL. FFmpeg opens it for section downloads, so yt-dlp only reports FFmpeg's exit code."""
    message = str(error).lower()
    return "http error 403" in message or "ffmpeg exited with code" in message


def _wait_before_retry(attempt):
    for _ in range(LINK_RETRY_WAIT_S * attempt * 2):
        check_cancelled()
        time.sleep(.5)


# Best stream whose smaller side is ≤1080 ("res" = smaller dimension, so vertical 1080x1920 counts as 1080p);
# yt-dlp still takes a bigger one when nothing smaller exists.
AI_CLIP_SORT = ["res:1080"]


def _yt_download_ranges_batch(url, ranges, work_dir, upd, progress_start, progress_span, browser, platform="youtube"):
    """Download the AI ranges, asking again only for the ones YouTube refused, and keep completed ranges on later failure."""
    done, pending, error = {}, list(enumerate(ranges)), None
    for attempt in range(LINK_ATTEMPTS):
        if attempt:
            _wait_before_retry(attempt)
        got, error, refused = _download_batch(url, pending, Path(work_dir) / "ranges" / str(attempt), upd, progress_start,
                                              progress_span, browser, platform, len(ranges))
        done.update(got)
        pending = [(index, item) for index, item in pending if index not in done]
        if not pending or not refused:
            break
    if not done:
        raise RuntimeError(error or f"No se pudo descargar ningún clip de {PLATFORM_LABELS[platform]}.")
    return [done[index] for index in sorted(done)], error if pending else None


def _refused_message(platform):
    return f"{PLATFORM_LABELS[platform]} rechazó la descarga varias veces. Esperá unos minutos e intentá de nuevo."


def _download_batch(url, pending, work_dir, upd, progress_start, progress_span, browser, platform, overall):
    """One extraction for every pending (index, range). Returns ({index: result}, error text or None, refused)."""
    import yt_dlp
    ranges = [item for _, item in pending]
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
        width = progress_span / overall
        progress = progress_start + width * (overall - total + number - 1 + fraction)
        upd(progress, f"Descargando clip {pending[number - 1][0] + 1} de {overall}…")

    # AI clips end up as 1080p-or-smaller shorts: a 4K/1440p source only makes the download and every re-encode slower.
    opts = _yt_opts(youtube=platform == "youtube", format="bv*+ba/b", format_sort=AI_CLIP_SORT,
                    outtmpl=str(work_dir / "clip_%(section_number)03d.%(ext)s"),
                    merge_output_format="mp4", download_ranges=lambda _info, _ydl: sections,
                    force_keyframes_at_cuts=True, progress_hooks=[report_progress],
                    **(_youtube_cookie_opts(browser) if platform == "youtube" else {}))
    download_error, refused = None, False
    try:
        with yt_dlp.YoutubeDL(opts) as y:
            y.extract_info(url, download=True)
    except Exception as error:
        check_cancelled()  # a cancel raised inside a progress hook arrives wrapped by yt-dlp
        refused = _refused(error)
        download_error = _refused_message(platform) if refused else str(link_error(error, platform, browser))

    outputs = {}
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
            if clip_info["duration_ms"] > expected_ms + EXACT_CUT_SLACK_MS:
                raise RuntimeError(f"{PLATFORM_LABELS[platform]} devolvió más video del tramo solicitado; no se guardó el archivo.")
        except Exception as error:
            if download_error is None:
                download_error = clean_err(error)
            continue
        result = dict(item)
        result["path"] = clip_path
        outputs[pending[index - 1][0]] = result
    return outputs, download_error, refused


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
        raise link_error(e, session_choice=False) from e
    return register_asset(i.get("title") or "YouTube", path, "youtube", url, upd)


# ---------------- Twitch / Kick preview proxy ----------------
# The browser cannot read Twitch's CDN (no CORS) and Kick's HLS needs a player: the local server fetches the lowest
# quality playlist and its segments on behalf of the page. Clients only ever send an opaque token and a file name;
# every URL that is fetched was either resolved by yt-dlp for that VOD or listed inside the playlist it returned.
PREVIEW_TTL_SECONDS = 6 * 3600
PREVIEW_MAX_TOKENS = 50
PREVIEW_MAX_REFS = 100_000
PREVIEW_PLAYLIST_LIMIT = 2 * 1024 * 1024
PREVIEW_SEGMENT_LIMIT = 20 * 1024 * 1024
PREVIEW_FETCH_TIMEOUT = 20
PREVIEW_FETCH_DEADLINE = 60
PREVIEW_PLAYLIST_NAME = "index.m3u8"
# CDN domains used by Twitch (cloudfront.net, ttvnw.net) and Kick (kick.com, cloudfront.net, live-video.net).
PREVIEW_HOST_SUFFIXES = (".cloudfront.net", ".ttvnw.net", ".twitch.tv", ".kick.com", ".live-video.net")
PREVIEW_NAME_RE = re.compile(r"[A-Za-z0-9._-]{1,200}")
PREVIEW_TOKEN_RE = re.compile(r"[0-9a-f]{32}")
PREVIEW_CONTENT_TYPES = {
    "m3u8": "application/vnd.apple.mpegurl", "ts": "video/mp2t", "m4s": "video/mp4", "mp4": "video/mp4",
    "m4v": "video/mp4", "m4a": "audio/mp4", "aac": "audio/aac", "mp3": "audio/mpeg", "vtt": "text/vtt",
}
_URI_ATTR = re.compile(r'URI="([^"]*)"')
_previews = {}
_previews_lock = threading.Lock()


class PreviewError(Exception):
    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


def _preview_host_ok(host):
    host = (host or "").lower()
    return bool(host) and any(host.endswith(suffix) for suffix in PREVIEW_HOST_SUFFIXES)


def _preview_url_ok(url):
    if any(ord(ch) <= 0x20 or ord(ch) == 0x7f for ch in url):   # spaces/control characters: never a valid CDN reference
        return False
    try:
        parsed = urlparse(url)
        return (parsed.scheme == "https" and parsed.username is None and parsed.password is None
                and parsed.port in (None, 443) and _preview_host_ok(parsed.hostname))
    except ValueError:
        return False


def register_preview(source_url):
    """Remember a yt-dlp-resolved HLS playlist URL behind a fresh opaque token. Returns the token, or None."""
    if not isinstance(source_url, str) or not _preview_url_ok(source_url):
        return None
    now = time.time()
    token = secrets.token_hex(16)
    with _previews_lock:
        for key in [k for k, v in _previews.items() if now - v["created"] > PREVIEW_TTL_SECONDS]:
            del _previews[key]
        while len(_previews) >= PREVIEW_MAX_TOKENS:
            del _previews[min(_previews, key=lambda k: _previews[k]["created"])]
        _previews[token] = {"source": source_url, "created": now, "refs": {PREVIEW_PLAYLIST_NAME: source_url}, "mapped": {}}
    return token


def preview_path(token):
    return f"/api/stream-preview/{token}/{PREVIEW_PLAYLIST_NAME}"


def preview_url_for(token, name):
    """Server-side URL for a file name previously handed to the player, or None when unknown/expired."""
    if not PREVIEW_TOKEN_RE.fullmatch(token or "") or not PREVIEW_NAME_RE.fullmatch(name or "") or name.startswith("."):
        return None
    with _previews_lock:
        entry = _previews.get(token)
        if not entry or time.time() - entry["created"] > PREVIEW_TTL_SECONDS:
            _previews.pop(token, None)
            return None
        return entry["refs"].get(name)


def _preview_ref(entry, base_url, ref):
    """Map a playlist reference to a client-safe name, or None when it must be dropped."""
    ref = ref.strip()
    if not ref or len(ref) > 2048:
        return None
    try:
        absolute = urljoin(base_url, ref)
        parsed = urlparse(absolute)
    except ValueError:
        return None
    if not _preview_url_ok(absolute):
        return None
    source = urlparse(entry["source"])
    directory, _, leaf = parsed.path.rpartition("/")
    ext = leaf.rpartition(".")[2].lower() if "." in leaf else ""
    ext = ext if re.fullmatch(r"[a-z0-9]{1,5}", ext) else "bin"
    plain = (parsed.hostname == source.hostname and directory == source.path.rpartition("/")[0]
             and not parsed.query and not parsed.params and PREVIEW_NAME_RE.fullmatch(leaf) and not leaf.startswith("."))
    with _previews_lock:
        refs, mapped = entry["refs"], entry["mapped"]
        if plain and refs.get(leaf, absolute) == absolute:
            name = leaf
        elif absolute in mapped:
            return mapped[absolute]
        else:
            counter = len(refs)
            name = f"x{counter}.{ext}"
            while name in refs:
                counter += 1
                name = f"x{counter}.{ext}"
        if name not in refs and len(refs) >= PREVIEW_MAX_REFS:
            return None
        refs[name] = absolute
        if not (plain and name == leaf):
            mapped[absolute] = name
    return name


def rewrite_preview_playlist(entry, base_url, text):
    """Rewrite an HLS playlist so every reference points back at this proxy by name; drop everything unsafe."""
    out, pending = [], []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("#"):
            match = _URI_ATTR.search(line)
            if match:
                name = _preview_ref(entry, base_url, match.group(1))
                if name is None:
                    continue
                line = line[:match.start()] + f'URI="{name}"' + line[match.end():]
            if line.startswith("#EXTINF") or line.startswith("#EXT-X-BYTERANGE") or line.startswith("#EXT-X-STREAM-INF"):
                pending.append(line)
            else:
                out.append(line)
            continue
        name = _preview_ref(entry, base_url, line)
        if name is not None:
            out.extend(pending)
            out.append(name)
        pending = []
    if out:
        out.append("")
    return "\n".join(out)




def fetch_preview_bytes(url, limit):
    """GET `url` (already validated) without following redirects; returns bytes, never more than `limit`."""
    import http.client, urllib.error, urllib.request

    class Handler(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    opener = urllib.request.build_opener(Handler)
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (ClipForge preview)", "Accept": "*/*"})
    deadline = time.time() + PREVIEW_FETCH_DEADLINE
    try:
        with opener.open(request, timeout=PREVIEW_FETCH_TIMEOUT) as response:
            declared = response.headers.get("Content-Length")
            if declared and declared.isdigit() and int(declared) > limit:
                raise PreviewError("El archivo de la vista previa es demasiado grande.", 502)
            chunks, size = [], 0
            # read1 returns what has arrived instead of blocking for a full chunk, so the deadline holds for slow hosts.
            read = getattr(response, "read1", response.read)
            while True:
                chunk = read(64 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > limit:
                    raise PreviewError("El archivo de la vista previa es demasiado grande.", 502)
                if time.time() > deadline:
                    raise PreviewError("La vista previa tardó demasiado en responder.", 504)
                chunks.append(chunk)
    except PreviewError:
        raise
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError):
        raise PreviewError("No pude cargar la vista previa desde la plataforma.", 502)
    return b"".join(chunks)


def preview_content(token, name):
    """Return (bytes, content_type) for a proxied preview file. Raises PreviewError."""
    url = preview_url_for(token, name)
    if url is None:
        raise PreviewError("La vista previa expiró. Cargá el enlace otra vez.", 404)
    ext = name.rpartition(".")[2].lower() if "." in name else ""
    if ext == "m3u8":
        raw = fetch_preview_bytes(url, PREVIEW_PLAYLIST_LIMIT)
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise PreviewError("La lista de reproducción no es válida.", 502)
        with _previews_lock:
            entry = _previews.get(token)
        if entry is None:
            raise PreviewError("La vista previa expiró. Cargá el enlace otra vez.", 404)
        return rewrite_preview_playlist(entry, url, text).encode("utf-8"), PREVIEW_CONTENT_TYPES["m3u8"]
    return fetch_preview_bytes(url, PREVIEW_SEGMENT_LIMIT), PREVIEW_CONTENT_TYPES.get(ext, "application/octet-stream")
