"""GIPHY search proxy. Needs the user's own free API key, kept in <storage>/secrets.json and never sent to the page.

The page only talks to this server: it asks for a search or an import and gets back ids, titles and preview
URLs. Every outgoing request is https to a *.giphy.com host (redirects included) with a timeout and size caps.
"""
import json
import os
import re
import threading
import urllib.error
import urllib.request
import uuid
from urllib.parse import urlencode, urlparse

from flask import Blueprint, jsonify, request

from . import ingest
from .config import IMPORTS, STORAGE
from .jobs import start_job

bp = Blueprint("giphy", __name__)

API = "https://api.giphy.com/v1"
ATTRIBUTION = "Powered by GIPHY"
TIMEOUT = 10
LIMIT = 24
MAX_JSON_BYTES = 2 * 1024 * 1024
MAX_DOWNLOAD_BYTES = 15 * 1024 * 1024
MAX_OFFSET = 4999
KEY_RE = re.compile(r"[A-Za-z0-9]{16,64}")
ID_RE = re.compile(r"[A-Za-z0-9]{1,40}")
TYPES = ("gifs", "stickers")
_LOCK = threading.Lock()   # secrets.json read-modify-write


class GiphyError(Exception):
    """A problem with a message that is safe to show to the user (never contains the key)."""
    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


# ---------- key storage ----------
def _secrets_path():
    return STORAGE / "secrets.json"


def _read_secrets():
    try:
        data = json.loads(_secrets_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_secrets(data):
    path = _secrets_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"secrets.{uuid.uuid4().hex[:8]}.tmp")
    try:
        tmp.write_text(json.dumps(data), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)          # best effort; Windows only honours the read-only bit
        except OSError:
            pass
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def get_key():
    key = _read_secrets().get("giphy_key")
    return key if isinstance(key, str) and KEY_RE.fullmatch(key) else None


# ---------- network ----------
def is_allowed_media_url(url):
    """https on giphy.com or a subdomain, default port, no credentials, no backslash tricks."""
    try:
        if not isinstance(url, str) or "\\" in url:
            return False
        p = urlparse(url)
        host = p.hostname or ""
        return (p.scheme == "https" and (host == "giphy.com" or host.endswith(".giphy.com"))
                and p.username is None and p.password is None and p.port in (None, 443))
    except ValueError:
        return False


def _redirect_handler():
    class Checked(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            if not is_allowed_media_url(newurl):
                raise urllib.error.URLError("Redirección a un sitio no permitido.")
            return super().redirect_request(req, fp, code, msg, headers, newurl)
    return Checked


def _real_open(url, timeout=TIMEOUT):
    if not is_allowed_media_url(url):
        raise GiphyError("GIPHY devolvió un archivo de un sitio no permitido.")
    opener = urllib.request.build_opener(_redirect_handler())
    return opener.open(urllib.request.Request(url, headers={"User-Agent": "ClipForgeStudio-GIPHY"}), timeout=timeout)


_open = _real_open   # tests replace this


def _friendly(error):
    """Map a network failure to a message that cannot leak the key (urllib messages may carry the URL)."""
    if isinstance(error, GiphyError):
        return error
    if isinstance(error, urllib.error.HTTPError):
        if error.code in (401, 403):
            return GiphyError("GIPHY no aceptó tu clave. Revisá que esté bien copiada o pegá otra.", 400)
        if error.code == 429:
            return GiphyError("Llegaste al límite de búsquedas de GIPHY. Probá de nuevo en un rato.", 429)
    return GiphyError("No pude hablar con GIPHY. Revisá tu conexión a internet.", 502)


def _fetch_json(url):
    try:
        with _open(url) as resp:
            data = resp.read(MAX_JSON_BYTES + 1)
        if len(data) > MAX_JSON_BYTES:
            raise ValueError("response too large")
        parsed = json.loads(data)
        if not isinstance(parsed, dict):
            raise ValueError("unexpected response")
        return parsed
    except Exception as e:      # noqa: BLE001 - everything is mapped to a safe message
        raise _friendly(e) from None


def _download(url, dest):
    """Stream url to dest, stopping at the size cap whatever the headers claim."""
    done = 0
    try:
        with _open(url) as resp, open(dest, "wb") as f:
            while True:
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                done += len(chunk)
                if done > MAX_DOWNLOAD_BYTES:
                    raise GiphyError(f"El GIF es demasiado grande (máximo {MAX_DOWNLOAD_BYTES // 1048576} MB).", 413)
                f.write(chunk)
    except Exception as e:      # noqa: BLE001
        dest.unlink(missing_ok=True)
        raise _friendly(e) from None


# ---------- helpers ----------
def _int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _result(item):
    """Only what the page needs: id, title, a preview on an allowed host and its dimensions."""
    if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not ID_RE.fullmatch(item["id"]):
        return None
    small = ((item.get("images") or {}).get("fixed_width_small")) or {}
    preview = next((u for u in (small.get("webp"), small.get("url")) if is_allowed_media_url(u)), None)
    if not preview:
        return None
    return {"id": item["id"], "title": str(item.get("title") or "")[:120], "preview": preview,
            "width": _int(small.get("width")), "height": _int(small.get("height"))}


def _missing_key():
    return GiphyError("Falta tu clave de GIPHY. Pegala en el panel de GIPHY para poder buscar.", 409)


def search(q, kind, offset):
    key = get_key()
    if not key:
        raise _missing_key()
    query = urlencode({"api_key": key, "q": q, "limit": LIMIT, "offset": offset, "rating": "pg-13", "lang": "es"})
    data = _fetch_json(f"{API}/{kind}/search?{query}")
    raw = data.get("data") if isinstance(data.get("data"), list) else []
    pagination = data.get("pagination") if isinstance(data.get("pagination"), dict) else {}
    return {"results": [r for r in map(_result, raw) if r], "next_offset": offset + len(raw), "total": _int(pagination.get("total_count"))}


def import_gif(gif_id, upd):
    key = get_key()
    if not key:
        raise _missing_key()
    upd(5, "Consultando GIPHY…")
    detail = _fetch_json(f"{API}/gifs/{gif_id}?{urlencode({'api_key': key})}")
    data = detail.get("data") if isinstance(detail.get("data"), dict) else {}
    images = data.get("images") if isinstance(data.get("images"), dict) else {}
    chosen = None
    for rendition in ("original", "fixed_height"):          # the full-quality GIF, else a smaller one
        info = images.get(rendition) if isinstance(images.get(rendition), dict) else None
        if not info or not info.get("url"):
            continue
        if not is_allowed_media_url(info["url"]):
            raise GiphyError("GIPHY devolvió un archivo de un sitio no permitido.")
        if _int(info.get("size")) <= MAX_DOWNLOAD_BYTES:
            chosen = info["url"]
            break
    if not chosen:
        raise GiphyError(f"El GIF es demasiado grande (máximo {MAX_DOWNLOAD_BYTES // 1048576} MB).", 413)
    IMPORTS.mkdir(parents=True, exist_ok=True)
    dest = IMPORTS / f"giphy_{gif_id}_{uuid.uuid4().hex[:8]}.gif"
    upd(20, "Descargando el GIF…")
    _download(chosen, dest)
    name = (str(data.get("title") or "").strip() or f"GIPHY {gif_id}")[:80]
    try:
        return ingest.register_asset(name, dest, "upload", None, upd)
    except Exception:
        dest.unlink(missing_ok=True)
        raise


# ---------- routes ----------
def _err(message, code=400):
    return jsonify({"error": message}), code


@bp.get("/api/giphy/status")
def status():
    return jsonify({"configured": get_key() is not None, "attribution": ATTRIBUTION})


@bp.post("/api/giphy/key")
def set_key():
    body = request.get_json(silent=True)
    key = body.get("key") if isinstance(body, dict) else None
    key = key.strip() if isinstance(key, str) else None
    if not key or not KEY_RE.fullmatch(key):
        return _err("Esa clave no tiene el formato de una clave de GIPHY (letras y números, sin espacios).")
    with _LOCK:
        data = _read_secrets()
        data["giphy_key"] = key
        _write_secrets(data)
    return jsonify({"configured": True})


@bp.delete("/api/giphy/key")
def delete_key():
    with _LOCK:
        data = _read_secrets()
        if "giphy_key" in data:
            del data["giphy_key"]
            if data:
                _write_secrets(data)
            else:
                _secrets_path().unlink(missing_ok=True)
    return jsonify({"configured": False})


@bp.get("/api/giphy/search")
def search_route():
    q = (request.args.get("q") or "").strip()
    kind = request.args.get("type", "gifs")
    if not q or len(q) > 100:
        return _err("Escribí qué querés buscar.")
    if kind not in TYPES:
        return _err("Elegí GIFs o stickers.")
    try:
        offset = int(request.args.get("offset", "0"))
    except ValueError:
        return _err("La posición de la búsqueda no es válida.")
    if not 0 <= offset <= MAX_OFFSET:
        return _err("La posición de la búsqueda no es válida.")
    try:
        return jsonify(search(q, kind, offset))
    except GiphyError as e:
        return _err(str(e), e.status)


@bp.post("/api/giphy/import")
def import_route():
    body = request.get_json(silent=True)
    body = body if isinstance(body, dict) else {}
    gif_id, kind = body.get("id"), body.get("type", "gifs")
    if get_key() is None:
        return _err(str(_missing_key()), 409)
    if not isinstance(gif_id, str) or not ID_RE.fullmatch(gif_id) or kind not in TYPES:
        return _err("Ese GIF no es válido.")
    return jsonify({"job_id": start_job("giphy-import", lambda upd: import_gif(gif_id, upd))})


def register(app):
    if bp.name not in app.blueprints:
        app.register_blueprint(bp)
