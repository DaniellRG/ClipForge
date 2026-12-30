import json, math, os, re, shutil, socket, subprocess, sys, tempfile, threading, time, uuid, webbrowser
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import urlopen
from flask import Flask, jsonify, request, send_file, send_from_directory, abort, make_response, Response

from . import ai, assistant, assistant_session, beats, secret_store, child_env, tracking, derive, encoders, export_names, facecam, faces, ingest, link_cache, media, peaks, projects, sfx, ssl_certs, thumbnail, titles, tts, vincular

ssl_certs.ensure_ca_bundle()   # before any HTTPS: Linux builds may not find the distro's CA certificates otherwise
child_env.restore_system_library_path()   # the distro's FFmpeg must not load the bundle's libraries
from .version import __version__
from .asset_presence import files_exist as _asset_files_exist
from .config import ALLOWED_EXT, CACHE, EXPORTS, IMPORTS, PROXIES, STORAGE, TEMP, THUMBS, WHISPER_MODEL, ensure_dirs
from .db import replace_transcription as db_replace_transcription
from .db import create_snapshot, delete_project, ex, init_db, one, prune_old_jobs, q, recover_interrupted_jobs, restore_snapshot, save_project
from .ffmpeg_utils import check_tools, probe, run_ffmpeg, silences
from .jobs import cancel_job, cancel_jobs_of_type, claim_retry, get_job, set_retry_data, start_job
from .project_listing import project_list_metadata
from .timeline_render import ASPECTS, is_looping_asset, cleanup_render_dirs, render_project

STATIC = Path(__file__).parent / "static"
app = Flask(__name__, static_folder=str(STATIC), static_url_path="")
app.config["MAX_CONTENT_LENGTH"] = None
ensure_dirs()
init_db()
from .ffmpeg_utils import ensure_path
ensure_path()


# ---------------- util ----------------
def err(msg, code=400):
    return jsonify({"error": msg}), code


class InvalidRequest(ValueError):
    pass


def json_object():
    body = request.get_json(silent=True)
    if body is None:
        if request.data:
            raise InvalidRequest("El cuerpo JSON está vacío o mal formado.")
        return {}
    if not isinstance(body, dict):
        raise InvalidRequest("El cuerpo debe ser un objeto JSON.")
    return body


def request_number(value, label):
    if isinstance(value, bool):
        raise InvalidRequest(f"{label} debe ser un número válido.")
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        raise InvalidRequest(f"{label} debe ser un número válido.")
    if not math.isfinite(number):
        raise InvalidRequest(f"{label} debe ser un número válido.")
    return number


def request_integer(value, label):
    number = request_number(value, label)
    if not number.is_integer():
        raise InvalidRequest(f"{label} debe ser un número entero.")
    return int(number)


def need_asset(aid):
    a = one("SELECT * FROM assets WHERE id=?", (aid,))
    if not a or a.get("source_type") == "youtube_clip_temp":
        abort(make_response(err("Medio no encontrado", 404)))
    return a


def asset_map():
    return {a["id"]: a for a in q("SELECT * FROM assets")}


def safe(s):
    return re.sub(r"[^\w\- ]+", "", s or "", flags=re.U).strip().replace(" ", "_")[:40] or "video"


def _pub(a, exists):
    a = dict(a)
    a["missing"] = not exists
    a["loops"] = is_looping_asset(a)
    a.pop("path", None)
    a.pop("proxy_path", None)
    return a


LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "[::1]", "::1"}
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


HOST_RE = re.compile(r"(\[[0-9a-f:]+\]|[a-z0-9.-]+)(?::\d{1,5})?")


def _hostname(host):
    """Host name of a Host/netloc value, or '' when it is not a plain host[:port]."""
    m = HOST_RE.fullmatch((host or "").strip().lower())
    return m.group(1) if m else ""


@app.before_request
def guard_local_origin():
    """The API has no login: only the editor page served from this machine may call it.
    Blocks DNS rebinding (foreign Host header) and cross-site requests from other web pages."""
    raw_host = request.headers.get("Host", "")  # werkzeug's request.host silently "repairs" malformed values
    if _hostname(raw_host) not in LOOPBACK_HOSTS:
        return err("Host no permitido.", 403)
    if not request.path.startswith("/api/"):
        return None
    if request.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
        return err("Solicitud de otro sitio bloqueada.", 403)
    origin = request.headers.get("Origin")
    if origin and request.method not in SAFE_METHODS:
        parsed = urlparse(origin)
        if parsed.netloc.lower() != raw_host.strip().lower() or _hostname(parsed.netloc) not in LOOPBACK_HOSTS:
            return err("Solicitud de otro sitio bloqueada.", 403)
    return None


@app.errorhandler(Exception)
def on_error(e):
    from werkzeug.exceptions import HTTPException
    if isinstance(e, HTTPException):
        return e
    import traceback
    traceback.print_exc()
    return err("Ocurrió un error interno. Revisá la consola de la aplicación para ver los detalles.", 500)


@app.errorhandler(InvalidRequest)
def on_invalid_request(e):
    return err(str(e), 400)


@app.errorhandler(media.MissingSource)
def on_missing_source(e):
    return err(str(e), 404)


# ---------------- páginas / estado ----------------
@app.get("/")
def index():
    return send_from_directory(STATIC, "index.html")


def desktop_tour():
    # WebView localStorage belongs to a random loopback port. Keep the desktop
    # high-water mark alongside user data, outside the installation directory.
    if "EXISTING_DESKTOP_INSTALL" not in app.config:
        return None
    try:
        seen = (STORAGE / "tour-version").read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        seen = ""
    if not updates.parse_version(seen):
        seen = ""
    return {"seen": seen, "existing": app.config["EXISTING_DESKTOP_INSTALL"]}


@app.post("/api/tour/seen")
def mark_tour_seen():
    state = desktop_tour()
    if state is None:
        abort(404)
    if not state["seen"] or updates.is_newer(__version__, state["seen"]):
        (STORAGE / "tour-version").write_text(__version__, encoding="ascii")
    return "", 204


@app.get("/api/health")
def health():
    t = check_tools()
    mods = {}
    for m in ("faster_whisper", "yt_dlp", "numpy"):
        try:
            __import__(m)
            mods[m] = True
        except Exception:
            mods[m] = False
    mods["cv2"] = faces.opencv_ok()
    return jsonify({"ffmpeg": bool(t["ffmpeg"]), "ffprobe": bool(t["ffprobe"]), "modules": mods, "storage": str(STORAGE),
                    "whisper_model": WHISPER_MODEL, "aspects": list(ASPECTS), "platform": sys.platform,
                    "version": __version__, "desktopTour": desktop_tour()})


@app.get("/api/presets")
def presets():
    saved = [{"id": r["id"], "name": r["name"], "style": json.loads(r["data"])}
             for r in q("SELECT id,name,data FROM caption_styles ORDER BY name COLLATE NOCASE")]
    return jsonify({"caption": ai.CAPTION_PRESETS, "caption_categories": ai.CAPTION_CATEGORIES, "caption_default": ai.caption_style("karaoke"), "saved_caption": saved})


def _caption_style_payload(body):
    name, style = body.get("name"), body.get("style")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
        return None, "El nombre debe tener entre 1 y 80 caracteres."
    clean, error = _clean_caption_style(style)
    return (None, error) if error else ((name.strip(), clean), None)


def _clean_caption_style(style):
    """Validated copy of a caption style, or (None, Spanish error). Shared by caption styles and "Mi estilo"."""
    if not isinstance(style, dict) or len(style) > 24:
        return None, "El diseño de subtítulos no es válido."
    allowed = {"label", "font", "base", "hl", "key", "out", "ow", "shadow", "upper", "box", "glow", "anim", "preset", "word", "keywords", "size", "brand"}
    if set(style) - allowed:
        return None, "El diseño contiene opciones no compatibles."
    clean = dict(style)
    for key in ("base", "hl", "key", "out"):
        value = clean.get(key)
        if value is not None and (not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value)):
            return None, f"El color {key} no es válido."
    for key, low, high in (("size", .01, .2), ("ow", 0, .5), ("shadow", 0, .5)):
        if key in clean:
            try:
                clean[key] = max(low, min(high, float(clean[key])))
            except (TypeError, ValueError):
                return None, f"El valor {key} no es válido."
    if "font" in clean and (not isinstance(clean["font"], str) or len(clean["font"]) > 64):
        return None, "La fuente no es válida."
    if clean.get("brand") is not None:
        brand = clean["brand"]
        if not isinstance(brand, dict) or not isinstance(brand.get("text"), str) or not brand["text"].strip() or len(brand["text"]) > 40:
            return None, "La marca debe tener entre 1 y 40 caracteres."
        color = brand.get("color", "#FFFFFF")
        if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            return None, "El color de la marca no es válido."
        clean["brand"] = {"text": brand["text"].strip(), "color": color}
    return clean, None


HEX = re.compile(r"#[0-9a-fA-F]{6}")
TEXT_KEYS = {"font", "size", "color", "stroke", "strokeW", "bg", "bgOpacity", "bold", "italic", "upper", "anim", "shadow"}


def _clean_text_style(text):
    if not isinstance(text, dict):
        return None, "El texto del estilo no es válido."
    if set(text) - TEXT_KEYS:
        return None, "El texto contiene opciones no compatibles."
    clean = {}
    for key, value in text.items():
        if key in ("color", "stroke", "bg"):
            if not isinstance(value, str) or not HEX.fullmatch(value):
                return None, "El color del texto no es válido."
            clean[key] = value
        elif key in ("bold", "italic", "upper"):
            clean[key] = bool(value)
        elif key == "anim":
            if value not in ("none", "pop", "fade", "bounce", "slide", "zoom", "blur", "typewriter"):
                return None, "La animación del texto no es válida."
            clean[key] = value
        elif key == "font":
            if not isinstance(value, str) or not 0 < len(value) <= 64:
                return None, "La fuente no es válida."
            clean[key] = value
        else:
            low, high = {"size": (.01, .3), "strokeW": (0, .5), "bgOpacity": (0, 1), "shadow": (0, .5)}[key]
            clean[key] = max(low, min(high, request_number(value, "El valor del texto")))
    return clean, None


def _style_payload(body):
    name, data = body.get("name"), body.get("data")
    if not isinstance(name, str) or not 0 < len(name.strip()) <= 60:
        return None, "El nombre debe tener entre 1 y 60 caracteres."
    if not isinstance(data, dict):
        return None, "El estilo no es válido."
    if len(json.dumps(data)) > 64_000:
        return None, "El estilo es demasiado grande."
    if set(data) - {"aspect", "captionStyle", "text", "silence"}:
        return None, "El estilo contiene opciones no compatibles."
    clean = {}
    if "aspect" in data:
        if not isinstance(data["aspect"], str) or data["aspect"] not in ASPECTS:
            return None, "El formato no es válido."
        clean["aspect"] = data["aspect"]
    if "captionStyle" in data:
        clean["captionStyle"], error = _clean_caption_style(data["captionStyle"])
        if error:
            return None, error
    if "text" in data:
        clean["text"], error = _clean_text_style(data["text"])
        if error:
            return None, error
    if "silence" in data:
        sil = data["silence"]
        if not isinstance(sil, dict) or set(sil) - {"noise_db", "min_dur", "pad"}:
            return None, "Los valores de silencios no son válidos."
        out = {}
        for key, label, low, high, message in (
                ("noise_db", "El nivel de ruido", -90, 0, "El nivel de ruido debe estar entre -90 y 0 dB."),
                ("min_dur", "La duración mínima", .1, 10, "La duración mínima debe estar entre 0,1 y 10 segundos."),
                ("pad", "El margen", 0, .5, "El margen debe estar entre 0 y 0,5 segundos.")):
            if key in sil:
                value = request_number(sil[key], label)
                if not low <= value <= high:
                    return None, message
                out[key] = value
        clean["silence"] = out
    return (name.strip(), clean), None


@app.get("/api/styles")
def styles_list():
    return jsonify([{"id": r["id"], "name": r["name"], "data": json.loads(r["data"]), "updated_at": r["updated_at"]}
                    for r in q("SELECT * FROM styles ORDER BY name COLLATE NOCASE")])


@app.post("/api/styles")
def style_save():
    payload, error = _style_payload(json_object())
    if error:
        return err(error)
    name, data = payload
    ex("INSERT INTO styles(name,data) VALUES(?,?) ON CONFLICT(name) DO UPDATE SET data=excluded.data,updated_at=CURRENT_TIMESTAMP",
       (name, json.dumps(data)))
    return jsonify({"id": one("SELECT id FROM styles WHERE name=?", (name,))["id"]}), 201


@app.delete("/api/styles/<int:sid>")
def style_delete(sid):
    if not one("SELECT id FROM styles WHERE id=?", (sid,)):
        return err("Ese estilo ya no existe.", 404)
    ex("DELETE FROM styles WHERE id=?", (sid,))
    return jsonify({"ok": True})


@app.post("/api/caption-styles")
def caption_style_create():
    payload, error = _caption_style_payload(json_object())
    if error:
        return err(error)
    name, style = payload
    ex("INSERT INTO caption_styles(name,data) VALUES(?,?) ON CONFLICT(name) DO UPDATE SET data=excluded.data,updated_at=CURRENT_TIMESTAMP",
       (name, json.dumps(style)))
    return jsonify({"ok": True})


@app.delete("/api/caption-styles/<int:sid>")
def caption_style_delete(sid):
    ex("DELETE FROM caption_styles WHERE id=?", (sid,))
    return jsonify({"ok": True})


@app.get("/api/jobs/<int:jid>")
def job(jid):
    j = get_job(jid)
    return jsonify(j) if j else err("No existe", 404)


# ---------------- biblioteca de medios ----------------
@app.get("/api/assets")
def assets():
    rows = q("SELECT * FROM assets WHERE source_type IS NULL OR source_type!='youtube_clip_temp' ORDER BY id DESC")
    existing = _asset_files_exist(a.get("path") for a in rows)
    return jsonify([_pub(asset, existing[index]) for index, asset in enumerate(rows)])


def _clear_asset_cache(aid):
    paths = [THUMBS / f"a{aid}.jpg", CACHE / f"peaks_{aid}.json"]
    try:
        paths.extend(CACHE.glob(f"sprite_v4_{aid}_*.jpg"))
    except OSError:
        pass
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def _projects_using_asset(aid):
    used_by = []
    for project in q("SELECT id,name,data FROM projects"):
        try:
            data = json.loads(project["data"] or "{}")
        except (TypeError, ValueError):
            return None
        if not isinstance(data, dict) or not isinstance(data.get("clips", []), list):
            return None
        if any(isinstance(clip, dict) and str(clip.get("asset")) == str(aid) for clip in data.get("clips", [])):
            used_by.append(project)
    return used_by


@app.post("/api/assets/upload")
def upload():
    f = request.files.get("file")
    if not f or not f.filename:
        return err("No llegó ningún archivo")
    ext = Path(f.filename).suffix.lower()
    if ext not in ALLOWED_EXT:
        return err(f"Formato no soportado ({ext})")
    dest = IMPORTS / f"{int(time.time())}_{uuid.uuid4().hex[:6]}{ext}"
    _save_upload(f, dest)
    name = request.form.get("name") or Path(f.filename).stem
    jid = start_job("import", lambda upd: ingest.register_asset(name, dest, "upload", None, upd),
                    cleanup=lambda: _discard_unregistered_upload(dest))
    return jsonify({"job_id": jid})


def _save_upload(f, dest):
    """Write the uploaded file; a failure part-way (disk full, dropped connection) leaves no half file behind."""
    try:
        f.save(dest)
    except BaseException:
        Path(dest).unlink(missing_ok=True)
        raise


def _discard_unregistered_upload(path):
    """Remove an uploaded file that never became (or no longer is) an asset."""
    if not one("SELECT id FROM assets WHERE path=?", (str(path),)):
        Path(path).unlink(missing_ok=True)


@app.post("/api/assets/<int:aid>/relink")
def relink_asset(aid):
    if not one("SELECT id FROM assets WHERE id=?", (aid,)):
        return err("Medio no encontrado", 404)
    f = request.files.get("file")
    if not f or not f.filename:
        return err("Elegí un archivo para relocalizar el medio.")
    ext = Path(f.filename).suffix.lower()
    if ext not in ALLOWED_EXT:
        return err(f"Formato no soportado ({ext})")
    dest = IMPORTS / f"relink_{aid}_{uuid.uuid4().hex[:8]}{ext}"
    _save_upload(f, dest)

    # The uploaded replacement is removed if the job fails or is cancelled before adopting it.
    return jsonify({"job_id": start_job("relink", lambda upd: ingest.relink_asset(aid, dest, upd),
                                        cleanup=lambda: _discard_unregistered_upload(dest))})


@app.get("/api/sfx")
def sfx_list():
    return jsonify(sfx.listing())


@app.post("/api/sfx/<name>")
def sfx_asset(name):
    if name not in sfx.LIBRARY:
        return err("Ese efecto no existe.", 404)
    aid, created = sfx.ensure(name)
    return jsonify({"asset_id": aid}), 201 if created else 200


@app.post("/api/sfx/<name>/download")
def download_desktop_sound(name):
    # WebView2 blocks browser downloads. Only copy a built-in effect to the app's exports folder.
    if "EXISTING_DESKTOP_INSTALL" not in app.config or name not in sfx.LIBRARY:
        return err("Ese efecto no existe.", 404)
    aid, _ = sfx.ensure(name)
    source = Path(need_asset(aid)["path"])
    EXPORTS.mkdir(parents=True, exist_ok=True)
    with source.open("rb") as stream:
        output = tempfile.NamedTemporaryFile(dir=EXPORTS, prefix=f"{name}_", suffix=".wav", delete=False)
        try:
            with output:
                shutil.copyfileobj(stream, output)
        except OSError:
            Path(output.name).unlink(missing_ok=True)
            raise
    return jsonify(asset_id=aid, filename=Path(output.name).name), 201


def _media_asset(aid):
    a = one("SELECT * FROM assets WHERE id=?", (aid,))
    return a if a and a.get("source_type") != "youtube_clip_temp" else None


def _source_seconds(a):
    return (a.get("duration_ms") or 0) / 1000


@app.post("/api/assets/<int:aid>/frame")
def asset_frame(aid):
    """Extract one frame of a video asset as a PNG image asset (used by the timeline "freeze frame")."""
    a = _media_asset(aid)
    if not a:
        return err("Medio no encontrado", 404)
    if a["kind"] != "video":
        return err("Solo se puede congelar un fotograma de un video.")
    src = Path(a["path"] or "")
    if not src.is_file():
        return err("El archivo ya no existe en disco", 404)
    t = request_number(json_object().get("t"), "El instante")
    length = _source_seconds(a)
    if t < 0 or t > length + 0.05:
        return err("El instante está fuera del video.")
    t = min(t, max(0.0, length - 0.1))   # a seek past the last frame yields nothing
    dest = IMPORTS / f"frame_{aid}_{uuid.uuid4().hex[:8]}.png"
    try:
        run_ffmpeg(["-ss", f"{t:.3f}", "-i", str(src), "-frames:v", "1", str(dest)])
        if not dest.is_file():
            raise RuntimeError("No pude extraer el fotograma.")
        result = ingest.register_asset(f"Fotograma {Path(a['name']).stem} {t:.2f}s", dest, "upload", None, lambda *_: None)
    except Exception:
        dest.unlink(missing_ok=True)
        raise
    return jsonify({"asset_id": result["asset_id"]}), 201


def _derive_source(aid, video_only):
    """The asset a derive job (reverse, stabilize) reads, and its range from the request. Raises InvalidRequest or returns an error response."""
    a = _media_asset(aid)
    if not a:
        return None, None, err("Medio no encontrado", 404)
    if a["kind"] == "image" or (video_only and a["kind"] != "video"):
        return None, None, err("Solo se puede estabilizar un video." if video_only else "Solo se puede invertir un video o un audio.")
    if not Path(a["path"] or "").is_file():
        return None, None, err("El archivo ya no existe en disco", 404)
    b = json_object()
    start, end = request_number(b.get("start"), "El inicio"), request_number(b.get("end"), "El final")
    length = _source_seconds(a)
    if start < 0 or end - start < 0.1 or end > length + 0.05:
        return None, None, err("El tramo está fuera del medio.")
    return a, (start, min(end, length) if length else end), None


@app.post("/api/assets/<int:aid>/reverse")
def asset_reverse(aid):
    """Job: a reversed copy of the range [start, end] of a video or audio asset, as a new "processed" asset."""
    a, rng, bad = _derive_source(aid, video_only=False)
    if bad:
        return bad
    return jsonify({"job_id": start_job("reverse", lambda upd: derive.reverse_asset(upd, a, *rng))})


@app.post("/api/assets/<int:aid>/stabilize")
def asset_stabilize(aid):
    """Job: a stabilized copy of the range [start, end] of a video asset (strength suave|normal|fuerte), as a new "processed" asset."""
    a, rng, bad = _derive_source(aid, video_only=True)
    if bad:
        return bad
    strength = json_object().get("strength")
    if not isinstance(strength, str) or strength not in derive.STRENGTHS:
        return err("El nivel de estabilización debe ser suave, normal o fuerte.")
    return jsonify({"job_id": start_job("stabilize", lambda upd: derive.stabilize_asset(upd, a, *rng, strength))})


AUDIO_RANGES = TEMP / "audio-ranges"
AUDIO_RANGE_ID = re.compile(r"[0-9a-f]{32}")


def _audio_range_path(token, suffix=".m4a"):
    return AUDIO_RANGES / f"{token}{suffix}" if AUDIO_RANGE_ID.fullmatch(token) else None


def _prune_audio_ranges(max_age_s=3600):
    """Exported ranges are throwaway downloads: drop any older than an hour."""
    for f in AUDIO_RANGES.glob("*"):
        try:
            if time.time() - f.stat().st_mtime > max_age_s:
                f.unlink()
        except OSError:
            pass


def _atempo_chain(speed):
    """FFmpeg atempo only accepts 0.5-2 per filter, so chain several for other speeds."""
    speed = min(4.0, max(0.25, speed))
    parts = []
    while speed > 2.0 + 1e-9:
        parts.append(2.0)
        speed /= 2.0
    while speed < 0.5 - 1e-9:
        parts.append(0.5)
        speed *= 2.0
    if abs(speed - 1.0) > 1e-6:
        parts.append(speed)
    return ",".join(f"atempo={p:.6f}" for p in parts)


@app.post("/api/assets/<int:aid>/audio-range")
def asset_audio_range(aid):
    """Export the audio of a clip's source range (in/dur in source seconds, with its speed) as an m4a download."""
    a = _media_asset(aid)
    if not a:
        return err("Medio no encontrado", 404)
    if a["kind"] == "image" or (a["kind"] == "video" and not a.get("has_audio")):
        return err("Ese medio no tiene audio.")
    src = Path(a["path"] or "")
    if not src.is_file():
        return err("El archivo ya no existe en disco", 404)
    b = json_object()
    start = request_number(b.get("in"), "El inicio")
    length = request_number(b.get("dur"), "La duración")
    speed = request_number(b.get("speed", 1), "La velocidad")
    total = _source_seconds(a)
    if start < 0 or length <= 0.05 or start + length > total + 0.1:
        return err("El tramo de audio está fuera del medio.")
    if speed <= 0:
        return err("La velocidad debe ser mayor que cero.")
    _prune_audio_ranges()
    token = uuid.uuid4().hex
    name = f"{safe(Path(a['name']).stem)}.m4a"

    def run(upd):
        AUDIO_RANGES.mkdir(parents=True, exist_ok=True)
        _prune_audio_ranges()
        out = AUDIO_RANGES / f"{token}.m4a"
        partial = AUDIO_RANGES / f".{token}.partial.m4a"
        args = ["-ss", f"{start:.3f}", "-t", f"{length:.3f}", "-i", str(src), "-vn"]
        chain = _atempo_chain(speed)
        if chain:
            args += ["-af", chain]
        args += ["-c:a", "aac", "-b:a", "192k", str(partial)]
        try:
            run_ffmpeg(args, duration_s=length / speed, on_progress=lambda p: upd(p * 100))
            (AUDIO_RANGES / f"{token}.txt").write_text(name, encoding="utf-8")
            partial.replace(out)
        finally:
            partial.unlink(missing_ok=True)
        return {"token": token, "name": name}
    return jsonify({"job_id": start_job("audio-range", run)})


@app.get("/api/audio-ranges/<token>/download")
def audio_range_download(token):
    path = _audio_range_path(token)
    if not path or not path.is_file():
        return err("Ese audio ya no existe.", 404)
    label = _audio_range_path(token, ".txt")
    try:
        name = label.read_text(encoding="utf-8") or "audio.m4a"
    except OSError:
        name = "audio.m4a"
    return send_file(path, mimetype="audio/mp4", as_attachment=True, download_name=name, max_age=0)


@app.get("/api/tts/voices")
def tts_voices():
    return jsonify({"available": tts.piper_available(), "voices": tts.voices()})


@app.post("/api/tts/voices/<voice>/download")
def tts_download(voice):
    if voice not in tts.CATALOG:
        return err("Esa voz no está en la lista.", 404)
    if not tts.piper_available():
        return err("Falta Piper, el motor de voz. Instalalo con: .venv\\Scripts\\python -m pip install -r requirements-tts.txt")
    return jsonify({"job_id": start_job("tts-voice", lambda upd: tts.download(voice, upd))})


@app.post("/api/tts")
def tts_generate():
    try:
        text, voice, speed = tts.validate(json_object())
    except tts.TTSError as e:
        return err(str(e))
    return jsonify({"job_id": start_job("tts", lambda upd: tts.synthesize(text, voice, speed, upd))})


@app.post("/api/assets/import-path")
def import_path():
    body = json_object()
    source = body.get("path", "")
    if not isinstance(source, str):
        raise InvalidRequest("La ruta del archivo debe ser texto.")
    p = Path(source.strip().strip('"'))
    if not p.is_file() or p.suffix.lower() not in ALLOWED_EXT:
        return err("No encuentro ese archivo o el formato no es compatible.")
    jid = start_job("import", lambda upd: ingest.register_asset(p.stem, p, "path", str(p), upd))
    return jsonify({"job_id": jid})


@app.get("/api/youtube/info")
def yt_info():
    try:
        return jsonify(ingest.yt_info(request.args["url"]))
    except ImportError:
        return err("Falta yt-dlp. Ejecutá install.bat otra vez.")
    except Exception as e:
        return _link_info_error(ingest.link_error(e, session_choice=False), e)


def _link_info_error(e, original):
    print(f"[clipforge] link info failed: {ingest.clean_err(original)}", file=sys.stderr)
    return err(str(e) if isinstance(e, ingest.LinkProblem) else "No pude leer ese link: " + ingest.clean_err(e))


@app.get("/api/youtube/clips/info")
def youtube_clips_info():
    """Clips-from-link info for YouTube, Twitch and Kick (the path is kept for compatibility)."""
    try:
        platform, url = ingest.normalize_clip_url(request.args.get("url", ""))
        browser = ingest.normalize_youtube_browser(request.args.get("browser") or None)
    except ValueError as e:
        return err(str(e))
    try:
        info, preview_source = ingest.yt_clip_info(url, platform, browser=browser)
        token = ingest.register_preview(preview_source) if preview_source else None
        if token:
            info["preview"] = ingest.preview_path(token)
        return jsonify(info)
    except ImportError:
        return err("Falta yt-dlp. Ejecutá install.bat otra vez.")
    except Exception as e:
        return _link_info_error(e, e.__cause__ or e)


@app.post("/api/assets/import-youtube")
def import_youtube():
    body = json_object()
    url = body.get("url")
    if not isinstance(url, str) or not url.strip():
        raise InvalidRequest("Pegá un enlace de YouTube válido.")
    jid = start_job("youtube", lambda upd: ingest.yt_download(url.strip(), body.get("height"), upd))
    return jsonify({"job_id": jid})


@app.get("/api/stream-preview/<token>/<path:name>")
def stream_preview(token, name):
    """Same-origin proxy for the Twitch/Kick preview player (see ingest.register_preview)."""
    try:
        body, content_type = ingest.preview_content(token, name)
    except ingest.PreviewError as e:
        return err(str(e), e.status)
    headers = {"X-Content-Type-Options": "nosniff",
               "Cache-Control": "no-store" if content_type == "application/vnd.apple.mpegurl" else "private, max-age=600"}
    return Response(body, mimetype=content_type, headers=headers)


def _youtube_clip_ranges(value):
    if not isinstance(value, list) or not 1 <= len(value) <= 20:
        raise ValueError("Elegí entre 1 y 20 tramos para crear clips.")
    ranges = []
    for item in value:
        if not isinstance(item, dict):
            raise ValueError("Hay un tramo de video inválido.")
        start, end = item.get("start_ms"), item.get("end_ms")
        if isinstance(start, bool) or isinstance(end, bool):
            raise ValueError("Los tiempos de los tramos deben ser números válidos.")
        try:
            start, end = int(start), int(end)
        except (TypeError, ValueError, OverflowError):
            raise ValueError("Los tiempos de los tramos deben ser números válidos.")
        if start < 0 or end - start < 100:
            raise ValueError("Cada tramo debe durar al menos 0,1 segundos.")
        ranges.append({"start_ms": start, "end_ms": end})
    return ranges


@app.post("/api/youtube/clips/manual")
def youtube_clips_manual():
    body = json_object()
    try:
        platform, url = ingest.normalize_clip_url(body.get("url"))
        browser = ingest.normalize_youtube_browser(body.get("browser")) if platform == "youtube" else None
        ranges = _youtube_clip_ranges(body.get("ranges"))
    except ValueError as e:
        return err(str(e))
    return jsonify({"job_id": start_job("youtube-clips", lambda upd: _youtube_manual_job(url, ranges, upd, browser, platform))})


_CLIP_COUNT_ERROR = "Elegí entre 1 y 20 sugerencias."
_CLIP_SECONDS_ERROR = "La duración debe estar entre 5 segundos y 30 minutos."


def _clip_seconds(value):
    if isinstance(value, bool):
        raise ValueError(_CLIP_SECONDS_ERROR)
    seconds = float(value)
    if not 5 <= seconds <= 1800:
        raise ValueError(_CLIP_SECONDS_ERROR)
    return seconds


def _clip_lengths(value):
    """Optional [{count, seconds}, ...]: several clip lengths in one request, 20 clips in total."""
    if not isinstance(value, list) or not value or not all(isinstance(item, dict) for item in value):
        raise ValueError("Indicá al menos una duración con su cantidad de clips.")
    lengths = []
    for item in value:
        count = item.get("count")
        if type(count) is not int or count < 1:
            raise ValueError(_CLIP_COUNT_ERROR)
        if item.get("seconds") is None:
            raise ValueError(_CLIP_SECONDS_ERROR)
        lengths.append((count, _clip_seconds(item["seconds"])))
    if sum(count for count, _ in lengths) > 20:
        raise ValueError(_CLIP_COUNT_ERROR)
    return lengths


@app.post("/api/youtube/clips/ai")
def youtube_clips_ai():
    body = json_object()
    try:
        platform, url = ingest.normalize_clip_url(body.get("url"))
        browser = ingest.normalize_youtube_browser(body.get("browser")) if platform == "youtube" else None
        count, duration_seconds, extra = None, None, {}
        if body.get("lengths") is not None:
            extra = {"lengths": _clip_lengths(body["lengths"])}
        else:
            if isinstance(body.get("count", 5), bool):
                raise ValueError(_CLIP_COUNT_ERROR)
            count = int(body.get("count", 5))
            if not 1 <= count <= 20:
                raise ValueError(_CLIP_COUNT_ERROR)
            duration_seconds = _clip_seconds(body.get("duration", 45))
    except (ValueError, TypeError, OverflowError) as e:
        return err(str(e))
    language = body.get("language")
    if language is not None and (not isinstance(language, str) or language not in {"es", "en", "pt", "fr", "it", "de"}):
        return err("El idioma de transcripción no es compatible.")
    model = body.get("model") or WHISPER_MODEL
    if not isinstance(model, str) or model not in {"tiny", "base", "small", "medium"}:
        return err("El modelo de transcripción no es compatible.")
    return jsonify({"job_id": start_job("youtube-clips-ai", lambda upd: _youtube_ai_job(url, count, duration_seconds, language, model, upd, browser, platform, **extra))})


@app.patch("/api/assets/<int:aid>")
def patch_asset(aid):
    need_asset(aid)
    name = json_object().get("name")
    if name is not None and (not isinstance(name, str) or len(name) > 240):
        raise InvalidRequest("El nombre debe ser texto de hasta 240 caracteres.")
    if name and name.strip():
        ex("UPDATE assets SET name=? WHERE id=?", (name.strip(), aid))
    return jsonify({"ok": True})


@app.delete("/api/assets/<int:aid>")
def del_asset(aid):
    a = need_asset(aid)
    used_by = _projects_using_asset(aid)
    if used_by is None:
        return err("No pude comprobar qué proyectos usan este medio; no lo eliminé.", 409)
    if used_by:
        names = ", ".join(f"{p['name']} (#{p['id']})" for p in used_by)
        return err(f"No se eliminó: este medio todavía se usa en {names}. Quitalo de esos proyectos y guardalos primero.", 409)
    for t in ("words", "segments", "ai_clips"):
        ex(f"DELETE FROM {t} WHERE asset_id=?", (aid,))
    ex("DELETE FROM assets WHERE id=?", (aid,))
    _remove_owned_media(a)
    _clear_asset_cache(aid)
    return jsonify({"ok": True})


def _remove_owned_media(asset):
    """Delete only files the app created: uploads/downloads in IMPORTS and proxies in PROXIES.
    A file the user imported by path is never touched, even if it is the asset's "proxy" (simple H.264 sources)."""
    owned = []
    if asset.get("source_type") in ("upload", "youtube", "processed"):   # processed = reverse/stabilize outputs
        owned.append((asset.get("path"), IMPORTS))
    owned.append((asset.get("proxy_path"), PROXIES))
    for value, root in owned:
        if not value:
            continue
        try:
            path = Path(value).resolve()
            if path.is_relative_to(root.resolve()):
                path.unlink(missing_ok=True)
        except (OSError, ValueError):
            pass


@app.get("/api/assets/<int:aid>/media")
def asset_media(aid):
    a = need_asset(aid)
    p = a["proxy_path"] or a["path"]
    if not p or not Path(p).exists():
        return err("El archivo ya no existe en disco", 404)
    return send_file(p, conditional=True, max_age=0)


@app.get("/api/assets/<int:aid>/thumb")
def asset_thumb(aid):
    a = need_asset(aid)
    if a["kind"] == "image":
        if not Path(a["path"] or "").is_file():
            raise media.MissingSource("El archivo ya no existe en disco")
        return send_file(a["path"], max_age=3600)
    t = media.with_source(a, lambda: media.thumb(a), proxy=True)
    return send_file(t, max_age=3600) if t else abort(404)


@app.get("/api/assets/<int:aid>/sprite")
def asset_sprite(aid):
    a = need_asset(aid)
    if a["kind"] != "video":
        abort(404)
    def arg(key, default=None):
        value = request.args.get(key)
        return default if value is None else request_number(value, key)
    start, duration, step = arg("start", 0), arg("duration"), arg("step")
    return send_file(media.with_source(a, lambda: media.sprite(a, start, duration, step)), max_age=3600)


@app.get("/api/assets/<int:aid>/peaks")
def asset_peaks(aid):
    a = need_asset(aid)
    if not a["has_audio"]:
        return jsonify({"per_sec": 20, "peaks": []})
    return Response(media.with_source(a, lambda: media.peaks(a)), mimetype="application/json")


# ---------------- IA ----------------
WHISPER_MODELS = {"tiny", "base", "small", "medium"}


def _whisper_model(value):
    """Only known model names: an arbitrary string would let faster-whisper download any Hugging Face repo or read a local path."""
    if value in (None, ""):
        return None
    if not isinstance(value, str) or value not in WHISPER_MODELS:
        raise InvalidRequest("El modelo de transcripción no es compatible.")
    return value


def _whisper_language(value):
    if value in (None, ""):
        return None
    if not isinstance(value, str) or not re.fullmatch(r"[a-z]{2,3}", value):
        raise InvalidRequest("El idioma de transcripción no es válido.")
    return value


@app.post("/api/assets/<int:aid>/transcribe")
def transcribe(aid):
    need_asset(aid)
    b = json_object()
    language, model = _whisper_language(b.get("language")), _whisper_model(b.get("model"))
    jid = start_job("transcribe", lambda upd: ai.transcribe(aid, upd, language, model))
    return jsonify({"job_id": jid})


@app.post("/api/assets/<int:aid>/detect-language")
def detect_asset_language(aid):
    a = need_asset(aid)
    if not a["transcribed"]:
        return err("Primero transcribí el audio.")
    model = _whisper_model(json_object().get("model"))
    jid = start_job("language", lambda upd: ai.detect_language(aid, upd, model))
    return jsonify({"job_id": jid})


@app.get("/api/assets/<int:aid>/transcript")
def transcript(aid):
    need_asset(aid)
    return jsonify(q("SELECT start_ms,end_ms,text FROM segments WHERE asset_id=? ORDER BY start_ms", (aid,)))


@app.post("/api/assets/<int:aid>/translate-lines")
def translate_caption_lines(aid):
    need_asset(aid)
    b = json_object()
    source, target = b.get("source_language"), b.get("target_language")
    texts = b.get("texts")
    if source not in ("en", "es") or target not in ("en", "es"):
        return err("La traducción de subtítulos está disponible entre inglés y español.")
    if not isinstance(texts, list) or len(texts) > 5000 or any(not isinstance(t, str) or len(t) > 1000 for t in texts):
        return err("Las frases para traducir no son válidas.")
    jid = start_job("translation", lambda upd: {"texts": ai.translate_lines(texts, source, target, upd)})
    return jsonify({"job_id": jid})


@app.post("/api/assets/<int:aid>/caption-lines")
def caption_lines(aid):
    a = need_asset(aid)
    b = json_object()
    if not a["transcribed"]:
        return err("Este medio todavía no está transcrito.")
    start = request_number(b.get("start", 0), "El inicio")
    end = request_number(b.get("end", a["duration_ms"] / 1000), "El final")
    if start < 0 or end <= start:
        raise InvalidRequest("El tramo de subtítulos no es válido.")
    lines = ai.caption_lines(aid, int(start * 1000), int(end * 1000),
                             bool(b.get("vertical", True)))
    return jsonify(lines)


@app.post("/api/assets/<int:aid>/silences")
def api_silences(aid):
    a = need_asset(aid)
    b = json_object()
    noise_db = request_number(b.get("noise_db", -35), "El nivel de ruido")
    min_dur = request_number(b.get("min_dur", .5), "La duración mínima")
    if not -90 <= noise_db <= 0:
        raise InvalidRequest("El nivel de ruido debe estar entre -90 y 0 dB.")
    if not .1 <= min_dur <= 10:
        raise InvalidRequest("La duración mínima debe estar entre 0,1 y 10 segundos.")
    if not a["has_audio"]:
        raise InvalidRequest("Ese medio no tiene audio.")
    path = a["path"]

    def run(upd):
        upd(0.1, "Buscando silencios…")
        return {"silences": [[round(x, 3), round(y, 3)] for x, y in silences(path, noise_db, min_dur)]}
    return jsonify({"job_id": start_job("silences", run)})


@app.post("/api/assets/<int:aid>/beats")
def api_beats(aid):
    a = need_asset(aid)
    if not a["has_audio"]:
        raise InvalidRequest("Ese medio no tiene audio.")
    path = a["path"]
    if not Path(path or "").is_file():
        raise InvalidRequest("El archivo de ese medio no está disponible.")
    return jsonify({"job_id": start_job("beats", lambda upd: beats.beats_cached(CACHE, aid, path, upd))})


@app.post("/api/assets/<int:aid>/scenes")
def api_scenes(aid):
    a = need_asset(aid)
    if a["kind"] != "video":
        return err("Solo para videos.")
    th = request_number(json_object().get("threshold", .32), "El umbral")
    if not .1 <= th <= .9:
        raise InvalidRequest("El umbral debe estar entre 0,1 y 0,9.")
    jid = start_job("scenes", lambda upd: {"times": media.scenes(a["proxy_path"] or a["path"], th)})
    return jsonify({"job_id": jid})


@app.post("/api/assets/<int:aid>/reframe")
def reframe(aid):
    """Detecta personas en [start,end] y devuelve la trayectoria de la cámara virtual (x normalizada, tiempos absolutos)."""
    a = need_asset(aid)
    b = json_object()
    start = request_number(b.get("start"), "El inicio")
    end = request_number(b.get("end"), "El final")
    if start < 0 or end <= start:
        raise InvalidRequest("El tramo para reencuadrar no es válido.")
    mode, who = b.get("mode", "follow"), request_integer(b.get("person", 0), "La persona")

    def run(upd):
        data = faces.analyze(a["proxy_path"] or a["path"], start, end, f"a{aid}", lambda p, m: upd(p, m))
        if not data["persons"]:
            return {"keys": None, "persons": 0, "message": "No detecté rostros en este tramo. Si es un personaje de juego o alguien de espaldas, usá «Seguir a un sujeto»."}
        keys = faces.keyframes(data, mode, who, end - start)
        return {"keys": [[round(start + t, 3), round(cx, 4)] for t, cx in keys], "persons": len(data["persons"]),
                "pct": [p["pct"] for p in data["persons"]]}
    return jsonify({"job_id": start_job("reframe", run)})


def _track_subject(s, start, end):
    """One {t, box} the user marked, checked against the clip range and the frame."""
    if not isinstance(s, dict):
        raise InvalidRequest("El recuadro del sujeto no es válido.")
    t0 = request_number(s.get("t"), "El momento")
    if not start <= t0 <= end:
        raise InvalidRequest("El momento marcado tiene que estar dentro del clip.")
    box = s.get("box")
    if (not isinstance(box, list) or len(box) != 4
            or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in box)):
        raise InvalidRequest("El recuadro del sujeto no es válido.")
    x, y, w, h = (float(v) for v in box)
    if x < 0 or y < 0 or w < 0.01 or h < 0.01 or x + w > 1.001 or y + h > 1.001:
        raise InvalidRequest("El recuadro del sujeto tiene que quedar dentro de la imagen.")
    return {"t": t0, "box": [x, y, w, h]}


@app.post("/api/assets/<int:aid>/track")
def track_subject(aid):
    """Follow the subject(s) the user boxed (`subjects`: [{t, box}], or one `t` + `box`); returns the camera path (x normalised, absolute times)."""
    a = need_asset(aid)
    b = json_object()
    start = request_number(b.get("start"), "El inicio")
    end = request_number(b.get("end"), "El final")
    if start < 0 or end <= start:
        raise InvalidRequest("El tramo para seguir al sujeto no es válido.")
    raw = b.get("subjects")
    if raw is None:
        raw = [{"t": b.get("t"), "box": b.get("box")}]
    if not isinstance(raw, list) or not raw:
        raise InvalidRequest("Marcá al menos un sujeto para seguir.")
    if len(raw) > tracking.MAX_SUBJECTS:
        raise InvalidRequest(f"Podés marcar hasta {tracking.MAX_SUBJECTS} sujetos.")
    subjects = [_track_subject(s, start, end) for s in raw]

    def run(upd):
        r = tracking.follow_many(a["proxy_path"] or a["path"], start, end, subjects, lambda p, m: upd(p, m))
        return {"keys": [[round(start + t, 3), cx] for t, cx in r["keys"]], "found_pct": r["found_pct"],
                "cuts": r["cuts"], "subjects": r["subjects"]}
    return jsonify({"job_id": start_job("track", run)})


@app.get("/api/assets/<int:aid>/hooks")
def hooks(aid):
    """Title ideas from `about` (what the user says the clip is about) or the asset name, plus its transcript."""
    a = need_asset(aid)
    seed = request_integer(request.args.get("seed", request.args.get("page", 0)), "La tanda de ideas")
    if seed < 0:
        raise InvalidRequest("La tanda de ideas no es válida.")
    key = None
    if request.args.get("start") is None and request.args.get("end") is None:
        segs = q("SELECT text FROM segments WHERE asset_id=? ORDER BY start_ms", (aid,))
    else:
        a_ms = int(request_number(request.args.get("start", 0), "El inicio") * 1000)
        b_ms = int(request_number(request.args.get("end", 24 * 3600), "El final") * 1000)
        if a_ms < 0 or b_ms <= a_ms:
            raise InvalidRequest("El tramo para buscar momentos no es válido.")
        segs = q("SELECT text FROM segments WHERE asset_id=? AND end_ms>? AND start_ms<? ORDER BY start_ms", (aid, a_ms, b_ms))
        key = (aid, a_ms, b_ms)
    text = " ".join(s["text"] for s in segs)
    listened = bool(segs) or bool(a["transcribed"])
    if not segs and key in _HEARD:
        text, listened = _HEARD[key], True
    about = (request.args.get("about") or "").strip()
    if len(about) > 80:
        raise InvalidRequest("La descripción del clip puede tener hasta 80 caracteres.")
    r = titles.generate(about or a["name"] or "", text, seed, described=bool(about))
    return jsonify({"text": text, "topic": r["topic"], "ideas": r["ideas"], "options": [i["text"] for i in r["ideas"]],
                    "page": seed, "speech": r["speech"], "listened": listened})


@app.post("/api/assets/<int:aid>/strong-moments")
def strong_moments(aid):
    """Source times of the loudest moments (shouts, laughs, hits) of a clip range, for the auto zoom."""
    a = need_asset(aid)
    b = json_object()
    start = request_number(b.get("start"), "El inicio")
    end = request_number(b.get("end"), "El final")
    if start < 0 or end <= start:
        raise InvalidRequest("El tramo para buscar momentos fuertes no es válido.")
    if not a["has_audio"]:
        raise InvalidRequest("Este video no tiene audio, así que no puedo encontrar momentos fuertes.")
    return jsonify({"moments": peaks.strong_moments(a["path"], start, min(end, start + 30 * 60))})


@app.post("/api/assets/<int:aid>/facecam")
def find_facecam(aid):
    """Where the streamer's webcam box is in a clip range, for the streamer layout: {box: {x, y, w, h}} or {box: null}."""
    a = need_asset(aid)
    b = json_object()
    start = request_number(b.get("start"), "El inicio")
    end = request_number(b.get("end"), "El final")
    if start < 0 or end <= start:
        raise InvalidRequest("El tramo para buscar la cámara no es válido.")
    return jsonify({"box": facecam.find(a["path"], start, end, a["width"] or 16, a["height"] or 9)})


THUMB_OUT = TEMP / "thumbnails"
HEX_COLOR = re.compile(r"#[0-9a-fA-F]{6}")


@app.post("/api/assets/<int:aid>/thumb-candidates")
def thumb_candidates(aid):
    """The best frames of a clip range for a thumbnail: sharp, with a big face, colourful and with action."""
    a = need_asset(aid)
    if a["kind"] != "video":
        raise InvalidRequest("Las miniaturas se arman desde un clip de video.")
    b = json_object()
    start = request_number(b.get("start"), "El inicio")
    end = request_number(b.get("end"), "El final")
    if start < 0 or end <= start:
        raise InvalidRequest("El tramo para buscar cuadros no es válido.")
    return jsonify({"frames": thumbnail.candidates(a["path"], start, end, a["width"] or 16, a["height"] or 9)})


@app.post("/api/assets/<int:aid>/thumbnail")
def make_thumbnail(aid):
    """Render the thumbnail PNG; the reply is a token for GET /api/thumbnails/<token>/download."""
    a = need_asset(aid)
    if a["kind"] != "video":
        raise InvalidRequest("Las miniaturas se arman desde un clip de video.")
    b = json_object()
    t = request_number(b.get("t"), "El instante")
    if t < 0 or t > _source_seconds(a) + .05:
        raise InvalidRequest("El instante está fuera del video.")
    size = b.get("size")
    if size not in thumbnail.SIZES:
        raise InvalidRequest("El tamaño de la miniatura no es válido.")
    style = b.get("style") or "impacto"
    if style not in thumbnail.STYLES:
        raise InvalidRequest("El estilo de la miniatura no es válido.")
    color = b.get("color") or "#FFFFFF"
    if not isinstance(color, str) or not HEX_COLOR.fullmatch(color):
        raise InvalidRequest("El color del título no es válido.")
    title = b.get("title") or ""
    if not isinstance(title, str) or len(title) > thumbnail.MAX_TITLE:
        raise InvalidRequest(f"El título puede tener hasta {thumbnail.MAX_TITLE} caracteres.")
    face = b.get("face_box")
    if not (isinstance(face, list) and len(face) == 4 and all(isinstance(v, (int, float)) and 0 <= v <= 1 for v in face)):
        face = None
    THUMB_OUT.mkdir(parents=True, exist_ok=True)
    for f in THUMB_OUT.glob("*.png"):   # throwaway downloads: keep the folder small
        try:
            if time.time() - f.stat().st_mtime > 3600:
                f.unlink()
        except OSError:
            pass
    token = uuid.uuid4().hex
    t = min(t, max(0.0, _source_seconds(a) - .1))
    thumbnail.render(a["path"], a["width"] or 1920, a["height"] or 1080, t, title, {"color": color, "style": style}, size, face, THUMB_OUT / f"{token}.png")
    name = f"{safe(Path(a['name']).stem)}_miniatura.png"
    return jsonify({"token": token, "name": name})


@app.get("/api/thumbnails/<token>/download")
def thumbnail_download(token):
    path = THUMB_OUT / f"{token}.png" if AUDIO_RANGE_ID.fullmatch(token) else None
    if not path or not path.is_file():
        return err("Esa miniatura ya no existe.", 404)
    return send_file(path, mimetype="image/png", as_attachment=True, download_name=request.args.get("name") or "miniatura.png", max_age=0)


# ---------------- AI assistant ----------------
# Keys go to the system secure store and never come back in a reply; the config file has none.
CHAT_MAX_MESSAGES, CHAT_MAX_CHARS = 40, 8000


def _assistant_public():
    cfg = assistant_session.load()
    providers = []
    for p in assistant.catalog():
        custom = cfg["base_url"] if p["id"] == cfg["provider"] else None
        providers.append({**p, "has_key": (not p["local"]) and secret_store.has_key(p["id"]),
                          "private": assistant.is_private(p["id"], custom)})
    return {**cfg, "providers": providers}


def _assistant_provider(b):
    cfg = assistant_session.load()
    pid = b.get("provider") or cfg["provider"]
    if pid not in secret_store.PROVIDERS:
        raise InvalidRequest("Proveedor desconocido.")
    custom = b.get("base_url") if "base_url" in b else (cfg["base_url"] if pid == cfg["provider"] else "")
    try:
        custom = assistant.base_url(pid, custom or None)
    except assistant.AssistantError as e:
        raise InvalidRequest(str(e))
    local = next(p for p in assistant.catalog() if p["id"] == pid)["local"]
    return cfg, pid, custom, None if local else secret_store.get_key(pid)


@app.get("/api/assistant/config")
def assistant_config():
    return jsonify(_assistant_public())


@app.put("/api/assistant/config")
def assistant_config_save():
    b = json_object()
    try:
        assistant_session.update(b.get("provider"), b.get("model"), b.get("base_url"))
    except assistant.AssistantError as e:
        raise InvalidRequest(str(e))
    return jsonify(_assistant_public())


@app.put("/api/assistant/key")
def assistant_key_save():
    b = json_object()
    pid = b.get("provider")
    if pid in ("ollama", "lmstudio"):
        raise InvalidRequest("Los modelos locales no necesitan clave.")
    try:
        secret_store.set_key(pid, b.get("key"))
    except secret_store.StoreUnavailable as e:
        return err(str(e), 503)
    except ValueError as e:
        raise InvalidRequest(str(e))
    return jsonify({"ok": True, "has_key": True})


@app.delete("/api/assistant/key")
def assistant_key_delete():
    pid = request.args.get("provider")
    if pid not in secret_store.PROVIDERS:
        raise InvalidRequest("Proveedor desconocido.")
    try:
        secret_store.delete_key(pid)
    except secret_store.StoreUnavailable as e:
        return err(str(e), 503)
    return jsonify({"ok": True, "has_key": False})


@app.post("/api/assistant/consent")
def assistant_consent():
    """The user agreed to send clip data to this cloud provider; asked once, shown always."""
    try:
        cfg = assistant_session.allow_cloud(json_object().get("provider"))
    except assistant.AssistantError as e:
        raise InvalidRequest(str(e))
    return jsonify({"cloud_ok": cfg["cloud_ok"]})


@app.post("/api/assistant/test")
def assistant_test():
    _, pid, custom, key = _assistant_provider(json_object())
    try:
        return jsonify(assistant.test_connection(pid, key=key, base_url=custom))
    except assistant.AssistantError as e:
        return err(str(e), 502)


def _clip_transcript(a, start, end):
    segs = q("SELECT text FROM segments WHERE asset_id=? AND end_ms>? AND start_ms<? ORDER BY start_ms",
             (a["id"], int(start * 1000), int(end * 1000)))
    if segs:
        return " ".join(s["text"] for s in segs)
    return _HEARD.get((a["id"], int(start * 1000), int(end * 1000)), "")


def _chat_clips(raw):
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise InvalidRequest("Los clips no son válidos.")
    clips = []
    for i, c in enumerate(raw[:assistant_session.MAX_CLIPS]):
        if not isinstance(c, dict):
            raise InvalidRequest("Los clips no son válidos.")
        aid = request_integer(c.get("asset_id"), "El medio del clip")
        a = one("SELECT * FROM assets WHERE id=?", (aid,))
        if not a or a.get("source_type") == "youtube_clip_temp":
            continue
        start = request_number(c.get("start", 0), "El inicio")
        end = request_number(c.get("end", _source_seconds(a)), "El final")
        if start < 0 or end <= start:
            raise InvalidRequest("El tramo de un clip no es válido.")
        name = c.get("name") if isinstance(c.get("name"), str) else ""
        clips.append({"asset": a, "start": start, "end": end, "name": name.strip()[:60] or f"Clip {i + 1}"})
    return clips


@app.post("/api/assistant/chat")
def assistant_chat():
    """Ask the chosen provider about the clips: {messages, tools?, clips?, include_frames?} -> {reply, tool_calls, usage, cost}."""
    b = json_object()
    msgs = b.get("messages")
    try:
        msgs = assistant.clean_messages(msgs)
        tools = assistant.clean_tools(b.get("tools"))
    except assistant.AssistantError as e:
        raise InvalidRequest(str(e)) from None
    # The chat itself keeps its stage B caps; agent rounds (tool calls and results) ride on top.
    if sum(1 for m in msgs if m["role"] != "tool" and not m.get("tool_calls")) > CHAT_MAX_MESSAGES:
        raise InvalidRequest("La conversación no es válida.")
    if any(m["role"] == "user" and len(m["content"]) > CHAT_MAX_CHARS for m in msgs):
        raise InvalidRequest("Un mensaje de la conversación no es válido.")
    cfg, pid, custom, key = _assistant_provider({})
    # The selected provider can change in another window between turns.
    if "destination" in b and b["destination"] != [pid, custom]:
        return jsonify({"error": "Cambió el destino del chat. Cierra y abre el asistente para continuar."}), 409
    private = assistant.is_private(pid, custom)
    provider = next(p for p in assistant.catalog() if p["id"] == pid)
    label = provider["label"]
    if not private and pid not in cfg["cloud_ok"]:
        return jsonify({"error": f"Para usar {label} hay que mandar tu pedido y los datos de los clips a sus servidores.",
                        "consent_required": True, "provider": pid}), 409
    if not provider["local"] and not key:
        raise InvalidRequest(f"Falta la clave de {label}: cargala en la configuración del asistente.")
    clips = _chat_clips(b.get("clips"))
    context, used = assistant_session.clip_context(clips, _clip_transcript)
    shots = []
    if b.get("include_frames") is True:
        first = next((c for c in clips if c["asset"]["kind"] == "video"), None)
        if first:
            shots = assistant_session.frames(first["asset"]["path"], first["start"], first["end"])
    try:
        out = assistant.chat(pid, cfg["model"], msgs, system=assistant_session.system_prompt(context, agent=bool(tools)),
                             frames=shots, key=key, base_url=custom, **({"tools": tools} if tools else {}))
    except assistant.AssistantError as e:
        return err(str(e), 502)
    return jsonify({**out, "private": private, "provider": pid, "sent": {"clips": used, "frames": len(shots)}})


# What a clip range said, heard for title ideas only (not stored as the asset's transcript).
_HEARD = {}
_HEARD_MAX, LISTEN_MAX_S = 32, 180


@app.post("/api/assets/<int:aid>/listen")
def listen(aid):
    """Transcribe only a clip's range (at most its first LISTEN_MAX_S seconds) so title ideas know what it is about."""
    a = need_asset(aid)
    b = json_object()
    start = request_number(b.get("start"), "El inicio")
    end = request_number(b.get("end"), "El final")
    if start < 0 or end <= start:
        raise InvalidRequest("El tramo para escuchar no es válido.")
    language, model = _whisper_language(b.get("language")), _whisper_model(b.get("model"))
    model = "tiny" if model == "tiny" else "base"      # the gist is enough here: heavier models only add waiting
    key = (aid, int(start * 1000), int(end * 1000))

    def run(upd):
        text = ai.transcribe_range(a["path"], float(start), float(min(end - start, LISTEN_MAX_S)),
                                   lambda p=None, m=None: upd(p, m), language, model) if a["has_audio"] else ""
        while len(_HEARD) >= _HEARD_MAX:
            _HEARD.pop(next(iter(_HEARD)))
        _HEARD[key] = text
        return {"speech": bool(text.strip())}
    return jsonify({"job_id": start_job("listen", run)})


def _score_asset(aid, count, tmin, tmax, upd, replace=True, heatmap=None):
    a = one("SELECT * FROM assets WHERE id=?", (aid,))
    segs = q("SELECT * FROM segments WHERE asset_id=? ORDER BY start_ms", (aid,))
    upd(10, "Buscando los mejores momentos…")
    if replace:
        ex("DELETE FROM ai_clips WHERE asset_id=?", (aid,))
    avoid = [(c["start_ms"], c["end_ms"]) for c in q("SELECT start_ms,end_ms FROM ai_clips WHERE asset_id=?", (aid,))]
    batch = int(time.time())
    chosen = ai.pick_clips(segs, count, tmin, tmax, avoid, heatmap=heatmap) if segs else ai.fallback_windows(a["path"], a["duration_ms"], count, tmin, tmax, avoid)
    ids = []
    for c in chosen:
        if a["duration_ms"]:
            c["end_ms"] = min(c["end_ms"], a["duration_ms"])     # the tail added after the last sentence can pass the end
        title = ai.title_from(c["text"]) if c["text"] else f"Momento {c['start_ms'] // 60000}:{c['start_ms'] // 1000 % 60:02d}"
        ids.append(ex("""INSERT INTO ai_clips(asset_id,start_ms,end_ms,title,total,label,parts_json,reasons_json,text,batch)
                         VALUES(?,?,?,?,?,?,?,?,?,?)""",
                      (aid, c["start_ms"], c["end_ms"], title, c["total"], ai.label_for(c["total"]),
                       json.dumps(c["parts"]), json.dumps(c["reasons"]), c["text"], batch)))
    return {"count": len(ids), "transcribed": bool(segs)}


def _discard_youtube_clip_asset(aid):
    asset = one("SELECT * FROM assets WHERE id=? AND source_type='upload'", (aid,))
    if not asset:
        return
    for table in ("words", "segments", "ai_clips"):
        ex(f"DELETE FROM {table} WHERE asset_id=?", (aid,))
    ex("DELETE FROM assets WHERE id=?", (aid,))
    storage_root = STORAGE.resolve()
    for key in ("path", "proxy_path"):
        try:
            path = Path(asset[key]).resolve() if asset.get(key) else None
            if path and path.is_relative_to(storage_root):
                path.unlink(missing_ok=True)
        except (OSError, ValueError):
            pass
    _clear_asset_cache(aid)


def _materialize_youtube_ranges(url, source_info, ranges, work_dir, upd, progress_start=0, progress_span=95, browser=None,
                               batch_extract=False, platform="youtube"):
    duration_ms = int(float(source_info.get("duration") or 0) * 1000)
    if not duration_ms:
        raise RuntimeError("No pude leer la duración del video de " + ingest.PLATFORM_LABELS[platform] + ".")
    for item in ranges:
        if item["end_ms"] > duration_ms:
            raise ValueError("Uno de los tramos termina después del final del video.")

    created_ids, created_paths, results = [], [], []
    title = str(source_info.get("title") or ingest.PLATFORM_FALLBACK_TITLES[platform]).strip()[:180]
    try:
        download_warning = None
        download_result = ingest.yt_download_ranges(url, ranges, work_dir, upd, progress_start, progress_span * .8,
                                                    browser=browser, batch_extract=batch_extract, platform=platform)
        if batch_extract:
            downloaded, download_warning = download_result
        else:
            downloaded = download_result
        total = len(downloaded)
        for index, item in enumerate(downloaded):
            source_path = item["path"]
            out = IMPORTS / f"youtube_clip_{uuid.uuid4().hex}{source_path.suffix.lower()}"
            created_paths.append(out)
            shutil.move(str(source_path), str(out))
            base = progress_start + progress_span * .8 + progress_span * .2 * index / total
            span = progress_span * .2 / total
            upd(base, f"Guardando clip {index + 1} de {total} en Medios…")
            clip_title = str(item.get("title") or f"{title} — Clip {index + 1}")[:240]
            result = ingest.register_asset(clip_title, out, "upload", url,
                lambda progress=None, message=None, b=base, s=span: upd(b + (progress or 0) * s / 100,
                                                                        message or "Guardando clip editable…"))
            clip_id = result["asset_id"]
            created_ids.append(clip_id)
            results.append({"asset_id": clip_id, "title": clip_title, "start_ms": item["start_ms"], "end_ms": item["end_ms"],
                            "total": item.get("total"), "text": item.get("text", "")})
        return {"clips": results, "warning": download_warning}
    except Exception:
        for aid in created_ids:
            _discard_youtube_clip_asset(aid)
        for path in created_paths:
            try:
                orphan = one("SELECT id FROM assets WHERE path=? AND source_type='upload'", (str(path),))
                if orphan:
                    _discard_youtube_clip_asset(orphan["id"])
                if path.resolve().is_relative_to(IMPORTS.resolve()):
                    path.unlink(missing_ok=True)
            except (OSError, ValueError):
                pass
        raise


def _youtube_manual_job(url, ranges, upd, browser=None, platform="youtube"):
    with tempfile.TemporaryDirectory(prefix="youtube_clip_", dir=TEMP) as work:
        try:
            source_info = ingest.yt_info(url, platform, browser=browser)
        except ImportError:
            raise
        except Exception as e:
            raise ingest.link_error(e, platform, browser) from e
        return _materialize_youtube_ranges(url, source_info, ranges, work, upd, 5, 90, browser=browser, platform=platform)


def _cached_link_analysis(url, language, model):
    """A hidden asset holding the saved transcript of this link, plus its saved info; (None, None) when not saved."""
    data = link_cache.load(url, language, model)
    if not data:
        return None, None
    aid = ex("""INSERT INTO assets(name,kind,source_type,source_url,path,duration_ms,has_audio)
                VALUES(?,?,?,?,?,?,?)""", (str(data["info"].get("title") or "Audio temporal")[:180], "audio",
                                          "youtube_clip_temp", url, str(TEMP / f"cached_{uuid.uuid4().hex}.m4a"),
                                          data["duration_ms"], 1))
    try:
        db_replace_transcription(aid, [(aid, *r) for r in data["segments"]], [(aid, *r) for r in data["words"]],
                                 data.get("language"))
    except Exception:
        ingest.delete_temporary_asset(aid)
        return None, None
    return aid, data["info"]


def _save_link_analysis(url, language, model, aid, source_info):
    try:
        _write_link_analysis(url, language, model, aid, source_info)
    except Exception as e:     # the saved analysis is only a shortcut: never fail the clips because of it
        print(f"[clipforge] link analysis not saved: {e}", file=sys.stderr)


def _write_link_analysis(url, language, model, aid, source_info):
    segments = [[r["start_ms"], r["end_ms"], r["text"], r["confidence"]]
                for r in q("SELECT * FROM segments WHERE asset_id=? ORDER BY start_ms", (aid,))]
    if not segments:
        return          # nothing was said: the next run must look at the audio again
    words = [[r["start_ms"], r["end_ms"], r["text"], r["prob"]]
             for r in q("SELECT * FROM words WHERE asset_id=? ORDER BY start_ms", (aid,))]
    asset = one("SELECT duration_ms, detected_language FROM assets WHERE id=?", (aid,))
    info = {k: source_info.get(k) for k in ("title", "duration", "heatmap")}
    link_cache.save(url, language, model, {"info": info, "duration_ms": int(asset["duration_ms"] or 0),
                                           "segments": segments, "words": words, "language": asset["detected_language"]})


def _youtube_ai_job(url, count, duration_seconds, language, model, upd, browser=None, platform="youtube", lengths=None):
    temp_asset_id = None
    with tempfile.TemporaryDirectory(prefix="youtube_clip_", dir=TEMP) as work:
        try:
            model = model or WHISPER_MODEL
            temp_asset_id, source_info = _cached_link_analysis(url, language, model)
            if not temp_asset_id:
                # Each download extracts for itself (signed URLs stay fresh); the audio's info also carries the heatmap.
                source_info, audio_path = ingest.yt_download_audio_temp(url, work, upd, 2, 24, browser=browser, platform=platform)
                temp_asset_id, _ = ingest.register_temporary_asset(source_info.get("title") or "Audio temporal", audio_path, url)
                ai.transcribe(temp_asset_id, lambda progress=None, message=None: upd(26 + (progress or 0) * .45, message or "Analizando audio…"),
                              language=language, model=model)
                _save_link_analysis(url, language, model, temp_asset_id, source_info)
            else:
                upd(72, "Usando el análisis guardado de este video…")
            # Longest first: long windows are the hardest to place; later lengths avoid what is already chosen.
            targets = sorted(lengths or [(count, float(duration_seconds))], key=lambda t: -t[1])
            for index, (wanted, target) in enumerate(targets):
                _score_asset(temp_asset_id, wanted, max(5, target - 1), target + 1,
                             lambda progress=None, message=None: upd(73 + (progress or 0) * .07, message or "Buscando los mejores momentos…"),
                             replace=index == 0, heatmap=source_info.get("heatmap"))
            rows = q("SELECT * FROM ai_clips WHERE asset_id=? ORDER BY total DESC", (temp_asset_id,))
            suggestions = [_aiclip(row) for row in rows]
            if not suggestions:
                raise RuntimeError("No encontré momentos para sugerir en ese video.")
            # The link's own duration is in whole seconds, so it can be a little shorter than the audio.
            link_ms = int(float(source_info.get("duration") or 0) * 1000)
            ranges = [{"start_ms": c["start_ms"], "end_ms": link_ms if 0 < c["end_ms"] - link_ms < 1500 else c["end_ms"], "title": c["title"],
                       "total": c["total"], "text": c["text"]} for c in suggestions]
            upd(81, "Descargando solo los mejores tramos de video…")
            # The section batch extracts again right before downloading: signed media URLs and stream tokens expire
            # (YouTube after ~6 h, Twitch/Kick sooner) and the transcription above can take that long on a long VOD.
            return _materialize_youtube_ranges(url, source_info, ranges, work, upd, 81, 17,
                                               browser=browser, batch_extract=True, platform=platform)
        finally:
            if temp_asset_id:
                ingest.delete_temporary_asset(temp_asset_id)


@app.post("/api/assets/<int:aid>/ai-clips")
def ai_clips_run(aid):
    need_asset(aid)
    b = json_object()
    n = request_integer(b.get("count", 5), "La cantidad de clips")
    tmin = request_number(b.get("min", 20), "La duración mínima")
    tmax = request_number(b.get("max", 60), "La duración máxima")
    if n < 1 or tmin < 0 or tmax <= tmin:
        raise InvalidRequest("La cantidad y duración de los clips no son válidas.")
    return jsonify({"job_id": start_job("aiclips", lambda upd: _score_asset(aid, n, tmin, tmax, upd, not b.get("append")))})


def _aiclip(r):
    r = dict(r)
    r["parts"] = json.loads(r.pop("parts_json") or "{}")
    r["reasons"] = json.loads(r.pop("reasons_json") or "[]")
    return r


@app.get("/api/assets/<int:aid>/ai-clips")
def ai_clips_list(aid):
    return jsonify([_aiclip(r) for r in q("SELECT * FROM ai_clips WHERE asset_id=? ORDER BY total DESC", (aid,))])


@app.patch("/api/ai-clips/<int:cid>")
def ai_clip_patch(cid):
    b = json_object()
    clip = one("SELECT * FROM ai_clips WHERE id=?", (cid,))
    if not clip:
        return err("No existe", 404)
    start_ms, end_ms = clip["start_ms"], clip["end_ms"]
    if "start_ms" in b or "end_ms" in b:
        asset = one("SELECT duration_ms FROM assets WHERE id=?", (clip["asset_id"],))
        if not asset:
            return err("No existe el video de esta sugerencia.", 404)
        start_ms = request_integer(b.get("start_ms", start_ms), "El inicio")
        end_ms = request_integer(b.get("end_ms", end_ms), "El final")
        if start_ms < 0 or end_ms > asset["duration_ms"] or end_ms - start_ms < 100:
            return err("El inicio y el final tienen que quedar dentro del video y dejar al menos 0,1 s.")
    title = b.get("title")
    if title is not None and (not isinstance(title, str) or len(title) > 240):
        return err("El título no puede superar 240 caracteres.")
    ex("UPDATE ai_clips SET title=COALESCE(?,title), start_ms=?, end_ms=? WHERE id=?",
       (title, start_ms, end_ms, cid))
    return jsonify({"ok": True})


@app.delete("/api/ai-clips/<int:cid>")
def ai_clip_del(cid):
    ex("DELETE FROM ai_clips WHERE id=?", (cid,))
    return jsonify({"ok": True})


def _project_from_aiclip(c, opts, upd=None):
    a = one("SELECT * FROM assets WHERE id=?", (c["asset_id"],))
    keys = None
    layout = opts.get("layout", "fill")
    if layout == "follow":
        try:
            d = faces.analyze(a["proxy_path"] or a["path"], c["start_ms"] / 1000, c["end_ms"] / 1000, f"a{a['id']}", None)
            if d["persons"]:
                keys = [[round(c["start_ms"] / 1000 + t, 3), round(cx, 4)] for t, cx in
                        faces.keyframes(d, "follow", 0, (c["end_ms"] - c["start_ms"]) / 1000)]
        except Exception:
            keys = None
        if not keys:
            layout = "fill"
    p = projects.from_range(a, c["start_ms"] / 1000, c["end_ms"] / 1000, opts.get("aspect", "9:16"), layout,
                            opts.get("style", "karaoke"), c["title"], keys, opts.get("captions", True))
    if opts.get("captions", True) and isinstance(opts.get("captionStyle"), dict):
        style = opts["captionStyle"]
        p["captionStyle"] = style
        brand = style.get("brand")
        if isinstance(brand, dict) and brand.get("text"):
            p["clips"].append({"id": ai.uid(), "track": "tx", "type": "text", "start": 0,
                               "dur": (c["end_ms"] - c["start_ms"]) / 1000, "x": .94, "y": .07,
                               "scale": 1, "rot": 0, "opacity": .8,
                               "text": {"content": brand["text"], "font": "Arial", "size": .025,
                                        "color": brand.get("color", "#FFFFFF"), "stroke": "#000000",
                                        "strokeW": .04, "bg": "#000000", "bgOpacity": .25,
                                        "bold": True, "italic": False, "upper": False, "anim": "none", "shadow": .02}})
    return p


@app.post("/api/ai-clips/<int:cid>/project")
def aiclip_project(cid):
    c = one("SELECT * FROM ai_clips WHERE id=?", (cid,))
    if not c:
        return err("No existe", 404)
    b = json_object()

    def run(upd):
        p = _project_from_aiclip(c, b)
        pid = ex("INSERT INTO projects(name,data) VALUES(?,?)", (p["name"], json.dumps(p)))
        return {"project_id": pid}
    return jsonify({"job_id": start_job("aiproject", run)})


@app.post("/api/ai-clips/export")
def aiclips_export():
    """Exporta varios clips de la IA directo (lote)."""
    b = json_object()
    return jsonify({"job_id": start_job("aibatch", lambda upd: _run_ai_batch(b, upd), {"kind": "aibatch", "options": b})})


def _run_ai_batch(b, upd):
    ids = b.get("ids", [])
    out = []
    for i, cid in enumerate(ids):
        c = one("SELECT * FROM ai_clips WHERE id=?", (cid,))
        if not c:
            continue
        base = i / max(1, len(ids)) * 100
        span = 100 / max(1, len(ids))
        upd(base, f"Clip {i + 1} de {len(ids)}: preparando…")
        p = _project_from_aiclip(c, b)
        pid = ex("INSERT INTO projects(name,data) VALUES(?,?)", (p["name"], json.dumps(p)))
        result = _do_export(pid, p, {**b, "filename": c["title"] or b.get("filename")}, lambda pr=None, m=None: upd(base + (pr or 0) * span / 100, f"Clip {i + 1} de {len(ids)}: {m or 'renderizando'}"))
        out.append(result)
        remaining = [item for item in ids[i + 1:] if one("SELECT id FROM ai_clips WHERE id=?", (item,))]
        set_retry_data(upd.job_id, {"kind": "aibatch", "options": {**b, "ids": remaining}})
    return {"exports": out}


# ---------------- proyectos ----------------
@app.get("/api/projects")
def projects_list():
    rows = q("SELECT id,name,created_at,updated_at,data FROM projects ORDER BY updated_at DESC")
    out = []
    for r in rows:
        r.update(project_list_metadata(r["id"], r.pop("data")))
        out.append(r)
    return jsonify(out)


def _project_payload(body, required=True):
    """Validate a project body; returns (name, data). data is None when optional and absent."""
    data = body.get("data")
    if data is None and not required:
        return None, None
    if not isinstance(data, dict) or not isinstance(data.get("tracks"), list) or not isinstance(data.get("clips"), list):
        raise InvalidRequest("El proyecto debe incluir las listas de pistas y clips.")
    name = data.get("name") or body.get("name") or "Proyecto"
    if not isinstance(name, str):
        raise InvalidRequest("El nombre del proyecto debe ser texto.")
    return name, data


@app.post("/api/projects")
def project_new():
    b = json_object()
    name, p = _project_payload(b, required=False)
    if p is None:
        name = b.get("name") or "Proyecto sin título"
        aspect = b.get("aspect", "9:16")
        if not isinstance(name, str) or aspect not in ASPECTS:
            raise InvalidRequest("El nombre o el formato del proyecto no son válidos.")
        p = projects.default_project(name, aspect)
    pid = ex("INSERT INTO projects(name,data) VALUES(?,?)", (name, json.dumps(p)))
    return jsonify({"id": pid})


@app.get("/api/projects/<int:pid>")
def project_get(pid):
    r = one("SELECT * FROM projects WHERE id=?", (pid,))
    if not r:
        return err("Proyecto no encontrado", 404)
    return jsonify({"id": pid, "name": r["name"], "data": json.loads(r["data"]), "revision": r["revision"]})


@app.put("/api/projects/<int:pid>")
def project_put(pid):
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return err("El cuerpo debe ser un objeto JSON.", 400)
    name, data = _project_payload(body)
    revision = body.get("revision")  # None: older clients, last write wins as before
    if revision is not None:
        revision = _revision(revision)
    status, rev = save_project(pid, name, json.dumps(data), revision)
    if status == "missing":
        return err("Proyecto no encontrado", 404)
    if status == "conflict":
        return _conflict(rev)
    return jsonify({"ok": True, "revision": rev})


def _revision(value):
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidRequest("La revisión debe ser un número entero.")
    return value


def _conflict(revision):
    return jsonify({"error": "Este proyecto se guardó desde otra pestaña o ventana. Recargalo para no pisar esos cambios.",
                    "conflict": True, "revision": revision}), 409


@app.delete("/api/projects/<int:pid>")
def project_del(pid):
    delete_project(pid)
    return jsonify({"ok": True})


# ---------------- versiones del proyecto ----------------
@app.get("/api/projects/<int:pid>/snapshots")
def snapshots_list(pid):
    if not one("SELECT 1 AS x FROM projects WHERE id=?", (pid,)):
        return err("Proyecto no encontrado", 404)
    # Clip count computed in SQLite, so listing never loads every stored project body.
    return jsonify(q("SELECT id,revision,name,reason,label,created_at, CASE WHEN json_valid(data) "
                     "AND json_type(data,'$.clips')='array' THEN json_array_length(data,'$.clips') END AS clips "
                     "FROM project_snapshots WHERE project_id=? ORDER BY id DESC", (pid,)))


@app.post("/api/projects/<int:pid>/snapshots")
def snapshot_create(pid):
    label = json_object().get("label")
    if label is not None and (not isinstance(label, str) or len(label) > 80):
        raise InvalidRequest("El nombre de la versión debe ser texto de hasta 80 caracteres.")
    sid = create_snapshot(pid, (label or "").strip() or None)
    if sid is None:
        return err("Proyecto no encontrado", 404)
    return jsonify({"id": sid}), 201


@app.post("/api/projects/<int:pid>/snapshots/<int:sid>/restore")
def snapshot_restore(pid, sid):
    body = json_object()
    if "revision" not in body:
        raise InvalidRequest("Falta la revisión del proyecto abierto.")
    status, rev = restore_snapshot(pid, sid, _revision(body["revision"]))
    if status == "missing":
        return err("Versión no encontrada", 404)
    if status == "conflict":
        return _conflict(rev)
    return jsonify({"ok": True, "revision": rev})


@app.delete("/api/projects/<int:pid>/snapshots")
def snapshots_delete_all(pid):
    if not one("SELECT 1 AS x FROM projects WHERE id=?", (pid,)):
        return err("Proyecto no encontrado", 404)
    n = one("SELECT COUNT(*) AS n FROM project_snapshots WHERE project_id=?", (pid,))["n"]
    ex("DELETE FROM project_snapshots WHERE project_id=?", (pid,))
    return jsonify({"ok": True, "deleted": n})


@app.delete("/api/projects/<int:pid>/snapshots/<int:sid>")
def snapshot_delete(pid, sid):
    ex("DELETE FROM project_snapshots WHERE id=? AND project_id=?", (sid, pid))
    return jsonify({"ok": True})


# ---------------- exportación ----------------
def _do_export(pid, proj, opts, upd):
    amap = asset_map()
    res = str(opts.get("resolution", "1080"))
    typed = export_names.clean(opts.get("filename"))   # the name typed in the export dialog
    if typed:
        name = export_names.reserve(EXPORTS, typed)   # an empty placeholder holds the name until the video replaces it
        out = EXPORTS / name
    else:
        base_name = f"{safe(proj.get('name'))}_{pid}_{res}p_{int(time.time())}.mp4"
        name, suffix = base_name, 1
        out = EXPORTS / name
        while out.exists():
            name = f"{base_name[:-4]}_{suffix}.mp4"
            suffix += 1
            out = EXPORTS / name
    partial = EXPORTS / f".{name[:-4]}.{time.time_ns()}.partial.mp4"
    published = False
    try:
        r = render_project(proj, amap, opts, upd, partial)
        partial.replace(out)
        published = True
        eid = ex("""INSERT INTO exports(project_id,name,file_path,width,height,fps,duration_ms,size_bytes,warning)
                    VALUES(?,?,?,?,?,?,?,?,?)""",
                 (pid, name, str(out), r["width"], r["height"], r["fps"], r["duration_ms"], out.stat().st_size, r["warning"]))
    except Exception:
        for path in (partial, out if published or typed else None):   # a reserved placeholder goes too
            if path:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass
        raise
    return {"export_id": eid, "name": name, "warning": r["warning"]}


@app.get("/api/encoders")
def encoders_list():
    """Codecs the export dialog can offer on this PC (hardware ones only after a successful test encode)."""
    return jsonify({"codecs": encoders.codec_options()})


@app.post("/api/projects/<int:pid>/export")
def export(pid):
    b = json_object()
    r = one("SELECT * FROM projects WHERE id=?", (pid,))
    if not r:
        return err("Proyecto no encontrado", 404)
    proj = b.get("data") or json.loads(r["data"])
    if not proj.get("clips"):
        return err("La línea de tiempo está vacía.")
    opts = {k: v for k, v in b.items() if k != "data"}
    try:
        opts.update(encoders.validate_export_options(opts))     # allow-lists for codec, resolution, fps, hardware
        export_names.validate(opts.get("filename"))
    except ValueError as e:
        raise InvalidRequest(str(e))
    retry = {"kind": "export", "project_id": pid, "project": proj, "options": opts}
    cancel_jobs_of_type("preview")   # the auto preview must never make an export wait for the render lock
    return jsonify({"job_id": start_job("export", lambda upd: _do_export(pid, proj, opts, upd), retry)})


PREVIEWS = TEMP / "previews"
PREVIEW_ID = re.compile(r"[0-9a-f]{32}")


def _preview_path(token):
    return PREVIEWS / f"{token}.mp4" if PREVIEW_ID.fullmatch(token) else None


def _prune_previews(max_age_s=3600):
    """Previews are throwaway: drop any left behind by a closed dialog or a crash."""
    for f in PREVIEWS.glob("*.mp4"):
        try:
            if time.time() - f.stat().st_mtime > max_age_s:
                f.unlink()
        except OSError:
            pass


@app.post("/api/projects/<int:pid>/preview")
def export_preview(pid):
    b = json_object()
    r = one("SELECT * FROM projects WHERE id=?", (pid,))
    if not r:
        return err("Proyecto no encontrado", 404)
    proj = b.get("data") or json.loads(r["data"])
    clips = proj.get("clips") if isinstance(proj, dict) else None
    if not clips:
        return err("La línea de tiempo está vacía.")
    try:
        start = request_number(b.get("start", 0), "El inicio")
    except InvalidRequest:
        return err("El inicio de la vista previa no es válido.")
    if start < 0:
        return err("El inicio de la vista previa no es válido.")
    seconds = request_number(b.get("seconds", 15), "La duración")
    if not 1 <= seconds <= 30:
        return err("La vista previa debe durar entre 1 y 30 segundos.")
    try:
        if not isinstance(clips, list) or not all(isinstance(c, dict) for c in clips):
            raise TypeError
        end = max(float(c.get("start", 0)) + float(c.get("dur", 0)) for c in clips)
        if not math.isfinite(end):
            raise ValueError
    except (TypeError, ValueError):
        return err("La línea de tiempo no es válida.")
    fps = b.get("fps") if b.get("fps") is not None else (proj.get("fps") or 30)
    try:
        fps = request_number(fps, "fps")
    except InvalidRequest:
        fps = 0
    if fps != int(fps) or not 1 <= fps <= 120:
        return err("Los fotogramas deben estar entre 1 y 120.")
    if start >= end:
        return err("El inicio está después del final del video.")
    _prune_previews()
    opts = {"resolution": "480", "fps": int(fps), "quality": "ligera",
            "window": [start, min(seconds, end - start)]}
    token = uuid.uuid4().hex

    def run(upd):
        PREVIEWS.mkdir(parents=True, exist_ok=True)
        _prune_previews()
        out = PREVIEWS / f"{token}.mp4"
        partial = PREVIEWS / f".{token}.partial.mp4"
        try:
            render_project(proj, asset_map(), opts, upd, partial)
            partial.replace(out)
        finally:
            partial.unlink(missing_ok=True)
        return {"preview_id": token}
    return jsonify({"job_id": start_job("preview", run)})


@app.get("/api/previews/<token>/stream")
def preview_stream(token):
    path = _preview_path(token)
    if not path or not path.exists():
        return err("Esa vista previa ya no existe.", 404)
    return send_file(path, mimetype="video/mp4", conditional=True, max_age=0)


@app.delete("/api/previews/<token>")
def preview_delete(token):
    path = _preview_path(token)
    if not path or not path.exists():
        return err("Esa vista previa ya no existe.", 404)
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass        # still being streamed (Windows keeps it open): _prune_previews removes it later
    return jsonify({"ok": True})


def _can_retry(row):
    """True when a failed/interrupted job still holds a payload retry_job can rebuild."""
    if row["status"] not in ("failed", "interrupted") or not row.get("retry_data"):
        return False
    try:
        retry = json.loads(row["retry_data"])
        return bool(retry) and (retry.get("kind") != "aibatch" or bool(retry.get("options", {}).get("ids")))
    except (TypeError, ValueError, AttributeError):
        return False


@app.get("/api/jobs")
def jobs_list():
    raw = request.args.get("limit", "50")
    if not raw.isdigit() or not 1 <= int(raw) <= 200:
        return err("limit debe ser un número entre 1 y 200.")
    rows = q("SELECT id,type,status,progress,message,error,created_at,updated_at,retry_data FROM jobs ORDER BY id DESC LIMIT ?", (int(raw),))
    for row in rows:
        row["retryable"] = _can_retry(row)
        row.pop("retry_data")
    return jsonify(rows)


@app.get("/api/jobs/retryable")
def retryable_jobs():
    rows = q("SELECT id,type,status,message,error,created_at,retry_data FROM jobs WHERE status IN ('failed','interrupted') AND retry_data IS NOT NULL ORDER BY id DESC")
    out = [row for row in rows if _can_retry(row)]
    for row in out:
        row.pop("retry_data")
    return jsonify(out)


@app.post("/api/jobs/<int:jid>/retry")
def retry_job(jid):
    job = one("SELECT status,retry_data FROM jobs WHERE id=?", (jid,))
    if not job:
        return err("No existe", 404)
    if job["status"] == "retried":
        return err("Este trabajo ya se reintentó.", 409)
    if job["status"] not in ("failed", "interrupted") or not job["retry_data"]:
        return err("Este trabajo no tiene una exportación para reintentar.")
    try:
        retry = json.loads(job["retry_data"])
        if retry.get("kind") == "export":
            pid, proj, opts = retry["project_id"], retry["project"], retry["options"]
            fn = lambda upd: _do_export(pid, proj, opts, upd)
        elif retry.get("kind") == "aibatch" and retry.get("options", {}).get("ids"):
            options = retry["options"]
            fn = lambda upd: _run_ai_batch(options, upd)
        else:
            return err("No puedo reconstruir los datos de este trabajo.")
    except (KeyError, TypeError, ValueError, AttributeError):
        return err("Los datos guardados para este trabajo no son válidos.")
    if not claim_retry(jid):  # a concurrent request already retried it
        return err("Este trabajo ya se reintentó.", 409)
    try:
        new_id = start_job(retry["kind"], fn, retry)
    except Exception:
        ex("UPDATE jobs SET status=?, message='Error' WHERE id=?", (job["status"], jid))  # retryable again
        raise
    ex("UPDATE jobs SET retry_data=NULL WHERE id=?", (jid,))  # the new job carries the payload now
    return jsonify({"job_id": new_id})


@app.post("/api/jobs/<int:jid>/cancel")
def cancel_job_route(jid):
    state = cancel_job(jid)
    if state is None:
        return err("No existe", 404)
    if state == "finished":
        return err("Este trabajo ya terminó.", 409)
    return jsonify({"ok": True, "state": state})


@app.get("/api/exports")
def exports_list():
    rows = q("SELECT * FROM exports ORDER BY id DESC")
    for r in rows:
        r["exists"] = Path(r["file_path"]).exists()
        r.pop("file_path")
    return jsonify(rows)


def _exp(eid):
    r = one("SELECT * FROM exports WHERE id=?", (eid,))
    if not r or not Path(r["file_path"]).exists():
        abort(make_response(err("Archivo no encontrado", 404)))
    return r


@app.get("/api/exports/<int:eid>/download")
def export_download(eid):
    r = _exp(eid)
    return send_file(r["file_path"], as_attachment=True, download_name=r["name"])


@app.get("/api/exports/<int:eid>/stream")
def export_stream(eid):
    return send_file(_exp(eid)["file_path"], conditional=True, max_age=0)


@app.delete("/api/exports/<int:eid>")
def export_del(eid):
    r = one("SELECT * FROM exports WHERE id=?", (eid,))
    if r:
        try:
            Path(r["file_path"]).unlink(missing_ok=True)
        except PermissionError:
            # Windows refuses to delete a file a player still has open: keep the row so the file is not orphaned.
            return err("El video está abierto en otro programa. Cerralo y volvé a intentar.", 409)
        ex("DELETE FROM exports WHERE id=?", (eid,))
    return jsonify({"ok": True})


@app.delete("/api/exports")
def exports_delete_all():
    deleted, busy = 0, []
    for r in q("SELECT id,name,file_path FROM exports ORDER BY id"):
        try:
            Path(r["file_path"]).unlink(missing_ok=True)
        except PermissionError:
            busy.append(r["name"])   # still open in a player: keep the row so the file is not orphaned
            continue
        ex("DELETE FROM exports WHERE id=?", (r["id"],))
        deleted += 1
    return jsonify({"ok": True, "deleted": deleted, "busy": busy})


@app.post("/api/open-exports-folder")
def open_folder():
    try:
        if sys.platform == "win32":
            os.startfile(str(EXPORTS))
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(EXPORTS)])
        else:
            subprocess.Popen(["xdg-open", str(EXPORTS)])
    except OSError as e:      # no file manager, or the folder was removed
        print(f"[clipforge] could not open the exports folder: {e}", file=sys.stderr)
        return err(f"No pude abrir la carpeta. Los videos están en: {EXPORTS}")
    return jsonify({"ok": True, "path": str(EXPORTS)})


def _port_in_use(host, port):
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex((host, port)) == 0


def _clipforge_running(url):
    """True when a ClipForge server already answers its health check at url."""
    try:
        with urlopen(url + "/api/health", timeout=2) as r:
            return r.status == 200 and "ffmpeg" in json.loads(r.read().decode("utf-8"))
    except Exception:
        return False


def _open_when_ready(url, timeout=60):
    """Open the editor only once the server answers, instead of racing it."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _clipforge_running(url):
            webbrowser.open(url)
            return True
        time.sleep(0.5)
    print(f"El servidor no respondió en {timeout} s. Revisá los mensajes de arriba y abrí {url} a mano cuando esté listo.")
    return False


def startup_housekeeping():
    """State left by a previous run and caches nobody needs any more. Only the instance that owns the port runs this."""
    recover_interrupted_jobs()
    ingest.cleanup_youtube_clip_temp()
    derive.cleanup_work()
    for step in (cleanup_render_dirs, media.sweep_caches, prune_old_jobs):
        try:
            step()
        except Exception:
            import traceback
            traceback.print_exc()   # housekeeping must never stop the app from starting
    vincular.start()


# In-app updates from GitHub Releases (routes behind guard_local_origin like every other API route).
from . import updates  # noqa: E402
updates.register(app)

# Downloadable content packs and the GIPHY search proxy (same local-origin guard).
from . import giphy, packs  # noqa: E402
packs.register(app)
giphy.register(app)

# Native screen recorder (Windows) and its global hotkey.
from . import recorder  # noqa: E402
recorder.register(app)
app.register_blueprint(vincular.api)


def run(host="127.0.0.1", port=None, open_browser=False):
    port = int(port or os.getenv("CLIPFORGE_PORT") or 8000)
    url = f"http://{host}:{port}"
    if _port_in_use(host, port):
        if _clipforge_running(url):
            print(f"ClipForge Studio ya está abierto en {url}")
            if open_browser:
                webbrowser.open(url)
            return 0
        print(f"No puedo iniciar: el puerto {port} está ocupado por otro programa.\n"
              f"Cerrá ese programa o elegí otro puerto, por ejemplo:  set CLIPFORGE_PORT=8010  y volvé a abrir run.bat")
        return 1
    # Only the instance that owns the port recovers state left by a previous run.
    startup_housekeeping()
    if open_browser:
        threading.Thread(target=_open_when_ready, args=(url,), daemon=True).start()
    print(f"ClipForge Studio en {url}  (cerrá esta ventana para salir)")
    recorder.start_hotkey()
    try:
        from waitress import serve
        serve(app, host=host, port=port, threads=16, max_request_body_size=20 * 1024 ** 3)
    except ImportError:
        app.run(host=host, port=port, threaded=True)
    finally:
        recorder.shutdown()     # a recording in progress is saved, not lost
    return 0


if __name__ == "__main__":
    sys.exit(run(open_browser="--open" in sys.argv))
