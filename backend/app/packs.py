"""Downloadable content packs (stickers, fonts, GIFs) hosted on this repository's GitHub Releases.

The catalog is embedded below (an identical copy lives in packaging/packs/catalog.json; a test keeps them in
sync) so it works inside the PyInstaller build without extra data files. A pack is a flat zip that is
downloaded as a job, verified against the catalog's SHA-256, extracted with strict checks into a temporary
folder and then moved into <storage>/packs/<id>/ in one rename. The client never supplies a URL.
"""
import hashlib
import json
import re
import shutil
import stat
import threading
import time
import urllib.request
import uuid
import zipfile
from pathlib import Path
from urllib.parse import unquote

from flask import Blueprint, jsonify, send_file

from . import ingest, updates
from .config import IMPORTS, STORAGE
from .jobs import get_job, start_job

bp = Blueprint("packs", __name__)

PACKS = STORAGE / "packs"
TIMEOUT = 15
KIND_EXTS = {
    "stickers": {".png", ".webp", ".gif"},
    "fonts": {".ttf", ".otf"},
    "gifs": {".gif", ".webp"},
}
# Licence/attribution texts travel inside every pack (CC BY-SA, OFL and Apache require it); they are never items.
DOC_EXTS = {".txt"}
MIME = {".png": "image/png", ".webp": "image/webp", ".gif": "image/gif", ".ttf": "font/ttf", ".otf": "font/otf"}
MAX_ZIP_BYTES = 200 * 1024 * 1024
MAX_ENTRIES = 500
MAX_ENTRY_BYTES = 25 * 1024 * 1024
MAX_TOTAL_BYTES = 300 * 1024 * 1024
MANIFEST = "pack.json"
RELEASE_PREFIX = updates.REPO_DOWNLOAD_PREFIX
SHA_RE = re.compile(r"[0-9a-f]{64}")
WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}

_LOCK = threading.RLock()            # install / delete / fonts rebuild
_DOWNLOAD_LOCK = threading.Lock()    # one pack download at a time, without holding the render job lock
_running = {}                        # pack id -> job id

# Keep identical to packaging/packs/catalog.json ("packs"); tests/test_packs.py compares them.
BUNDLED_CATALOG = [
    {
        "id": "openmoji-stickers",
        "kind": "stickers",
        "label": "Stickers OpenMoji",
        "size_bytes": 3166937,
        "sha256": "a171281ce3fb032f5a03c2af08e6b0b7e4d77689ebcf2e85773cb75ffba01e45",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-1/openmoji-stickers.zip",
        "license": "CC BY-SA 4.0",
        "attribution": "OpenMoji",
        "items_preview": [
            "Caras",
            "Gestos",
            "Corazones",
            "Fuego",
            "Estrellas"
        ]
    },
    {
        "id": "google-fonts-display",
        "kind": "fonts",
        "label": "Tipografías para títulos",
        "size_bytes": 663677,
        "sha256": "616c3a8e68afebfba06a4763ae872ac26498be50e7cb85d50a7f41eafbfa8bf7",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-1/google-fonts-display.zip",
        "license": "SIL OFL 1.1",
        "attribution": "Google Fonts",
        "items_preview": [
            "Anton",
            "Bebas Neue",
            "Montserrat ExtraBold",
            "Poppins Black",
            "Bangers",
            "Permanent Marker",
            "Pacifico",
            "Luckiest Guy"
        ]
    },
    {
        "id": "shapes-arrows",
        "kind": "stickers",
        "label": "Formas y flechas",
        "size_bytes": 1028883,
        "sha256": "d551b975a360a08975e3ca61acad3296df4f7b7ca6bd0aed3ef73561edf97352",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-1/shapes-arrows.zip",
        "license": "CC BY-SA 4.0",
        "attribution": "OpenMoji",
        "items_preview": [
            "Flechas",
            "Formas",
            "Señales",
            "Símbolos",
            "Botones"
        ]
    }
]
CATALOG = BUNDLED_CATALOG   # tests swap this list


class PackError(ValueError):
    """A problem with a message that is safe to show to the user."""


# ---------- catalog ----------
def _find(pid):
    return next((p for p in CATALOG if p.get("id") == pid), None)


def is_catalog_url(url):
    """Only https://github.com/DaniellRG/ClipForge/releases/download/<tag>/<file> (redirects are checked on download)."""
    if not isinstance(url, str) or not updates._https_host(url, {"github.com"}) or not updates.is_allowed_download_url(url):
        return False
    path = unquote(updates._https_host(url, {"github.com"}).path)
    return len(path[len(RELEASE_PREFIX):].split("/")) == 2


def is_available(pack):
    """Listed packs whose hash is still "pending" (not yet published) cannot be downloaded."""
    return bool(SHA_RE.fullmatch(str(pack.get("sha256") or ""))) and is_catalog_url(pack.get("url"))


def _pack_dir(pid):
    return PACKS / pid


def _read_manifest(pid):
    try:
        data = json.loads((_pack_dir(pid) / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("id") == pid and isinstance(data.get("files"), list) else None


def installed_files(pid):
    """Names listed in the manifest that still exist on disk (empty when the pack is not installed)."""
    manifest = _read_manifest(pid)
    if not manifest:
        return []
    names = []
    for f in manifest["files"]:
        name = f.get("name") if isinstance(f, dict) else None
        if (isinstance(name, str) and _safe_name(name) and Path(name).suffix.lower() not in DOC_EXTS
                and (_pack_dir(pid) / name).is_file()):
            names.append(name)
    return names


def listing():
    out = []
    for pack in CATALOG:
        files = installed_files(pack["id"])
        size = pack.get("size_bytes")
        entry = {"id": pack["id"], "kind": pack["kind"], "label": pack["label"],
                 "size_bytes": size if isinstance(size, int) and not isinstance(size, bool) else None,
                 "license": pack.get("license", ""), "attribution": pack.get("attribution", ""),
                 "items_preview": list(pack.get("items_preview") or []),
                 "available": is_available(pack), "installed": bool(files)}
        if files:
            entry["items"] = [{"name": n, "url": f"/api/packs/{pack['id']}/files/{n}"} for n in files]
        out.append(entry)
    return out


# ---------- network ----------
def _redirect_handler():
    return updates._redirect_handler(updates.is_allowed_download_url)


def _real_open(url, timeout=TIMEOUT):
    if not is_catalog_url(url):
        raise RuntimeError("La descarga no viene de un sitio permitido.")
    opener = urllib.request.build_opener(_redirect_handler())
    return opener.open(urllib.request.Request(url, headers={"User-Agent": "ClipForgeStudio-Packs"}), timeout=timeout)


_open = _real_open   # tests replace this


def _stream(resp, dest, upd):
    digest, done = hashlib.sha256(), 0
    total = int(resp.headers.get("Content-Length") or 0) or None
    with open(dest, "wb") as f:
        while True:
            chunk = resp.read(256 * 1024)
            if not chunk:
                break
            done += len(chunk)
            if done > MAX_ZIP_BYTES:
                raise PackError("El pack es demasiado grande.")
            f.write(chunk)
            digest.update(chunk)
            upd(2 + 70 * min(1.0, done / total) if total else None, f"Descargando… {done / 1048576:.1f} MB")
    return digest.hexdigest()


# ---------- extraction ----------
def _safe_name(name):
    """A plain file name: no separators, no drive/stream colon, no leading dot, no control chars, no reserved device names."""
    if not isinstance(name, str) or not 0 < len(name) <= 120 or name == MANIFEST:
        return False
    if any(c in name for c in '/\\:*?"<>|') or any(ord(c) < 32 for c in name):
        return False
    if name != name.strip() or name.startswith(".") or name.endswith("."):
        return False
    return name.split(".")[0].upper() not in WINDOWS_RESERVED


def _extract(zip_path, kind, dest):
    exts = KIND_EXTS[kind]
    try:
        z = zipfile.ZipFile(zip_path)
    except zipfile.BadZipFile as e:
        raise PackError("El archivo del pack está dañado.") from e
    with z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        if len(z.infolist()) > MAX_ENTRIES:
            raise PackError("El pack tiene demasiados archivos.")
        seen, files, total = set(), [], 0
        for info in infos:
            name = info.filename
            if not _safe_name(name):
                raise PackError(f"El pack trae una ruta no permitida: {name[:60]!r}.")
            if stat.S_ISLNK(info.external_attr >> 16) or info.flag_bits & 0x1:
                raise PackError("El pack trae un archivo no permitido (enlace o cifrado).")
            if Path(name).suffix.lower() not in exts | DOC_EXTS:
                raise PackError(f"El pack trae un tipo de archivo no permitido ({Path(name).suffix or 'sin extensión'}).")
            if name.lower() in seen:
                raise PackError("El pack trae nombres repetidos.")
            seen.add(name.lower())
            if info.file_size > MAX_ENTRY_BYTES:
                raise PackError("El pack trae un archivo demasiado grande.")
            written = 0
            with z.open(info) as src, open(dest / name, "wb") as out:
                while True:
                    chunk = src.read(256 * 1024)
                    if not chunk:
                        break
                    written += len(chunk)
                    total += len(chunk)
                    if written > MAX_ENTRY_BYTES or total > MAX_TOTAL_BYTES:   # the declared sizes may lie
                        raise PackError("El pack trae un archivo demasiado grande.")
                    out.write(chunk)
            files.append({"name": name, "size": written})
    if not files:
        raise PackError("El pack está vacío.")
    return files


def _swap_dir(tmp, final):
    """Move tmp into place; an existing final is moved aside first and removed afterwards."""
    old = None
    if final.exists():
        old = final.with_name(f"{final.name}.old-{uuid.uuid4().hex[:8]}")
        final.rename(old)
    try:
        tmp.rename(final)
    except BaseException:
        if old:
            old.rename(final)
        raise
    if old:
        shutil.rmtree(old, ignore_errors=True)


def fonts_dir():
    """Folder with every installed font file (merged copy of all fonts packs), for the renderer's fontsdir."""
    return PACKS / "_fonts"


def _rebuild_fonts():
    tmp = PACKS / f".tmp-fonts-{uuid.uuid4().hex[:8]}"
    tmp.mkdir(parents=True)
    try:
        for pack in CATALOG:
            if pack.get("kind") == "fonts":
                for name in installed_files(pack["id"]):
                    shutil.copyfile(_pack_dir(pack["id"]) / name, tmp / name)
        _swap_dir(tmp, fonts_dir())
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def download(pack, upd):
    pid, kind = pack["id"], pack["kind"]
    if not is_available(pack):
        raise PackError("Este pack todavía no está disponible para descargar.")
    PACKS.mkdir(parents=True, exist_ok=True)
    work = PACKS / f".tmp-{pid}-{uuid.uuid4().hex[:8]}"
    work.mkdir()
    try:
        upd(1, f"Descargando {pack['label']}…")
        with _open(pack["url"]) as resp:
            actual = _stream(resp, work / "download.zip", upd)
        if actual != pack["sha256"]:
            raise PackError("La suma SHA-256 de la descarga no coincide con la publicada. Se descartó el archivo.")
        upd(75, "Instalando…")
        out = work / "files"
        out.mkdir()
        files = _extract(work / "download.zip", kind, out)
        (out / MANIFEST).write_text(json.dumps({
            "id": pid, "kind": kind, "label": pack["label"], "license": pack.get("license", ""),
            "attribution": pack.get("attribution", ""), "sha256": actual, "installed_at": int(time.time()), "files": files,
        }, ensure_ascii=False), encoding="utf-8")
        with _LOCK:
            _swap_dir(out, _pack_dir(pid))
            if kind == "fonts":
                _rebuild_fonts()
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return {"pack": pid, "files": len(files)}


def remove(pid):
    with _LOCK:
        shutil.rmtree(_pack_dir(pid), ignore_errors=True)
        pack = _find(pid)
        if pack and pack.get("kind") == "fonts":
            PACKS.mkdir(parents=True, exist_ok=True)
            _rebuild_fonts()


# ---------- routes ----------
def _err(message, code=400):
    return jsonify({"error": message}), code


@bp.get("/api/packs")
def packs_list():
    return jsonify({"packs": listing()})


@bp.post("/api/packs/<pid>/download")
def packs_download(pid):
    pack = _find(pid)
    if not pack:
        return _err("Ese pack no está en la lista.", 404)
    if not is_available(pack):
        return _err("Este pack todavía no está disponible para descargar.", 409)
    with _LOCK:
        running = _running.get(pid) and get_job(_running[pid])
        if running and running["status"] in ("queued", "running"):
            return jsonify({"job_id": running["id"]})
        jid = start_job("pack", lambda upd: download(pack, upd), lock=_DOWNLOAD_LOCK)
        _running[pid] = jid
    return jsonify({"job_id": jid})


@bp.delete("/api/packs/<pid>")
def packs_delete(pid):
    if not _find(pid):
        return _err("Ese pack no está en la lista.", 404)
    remove(pid)
    return jsonify({"ok": True})


def _installed_item(pid, name):
    return _find(pid) is not None and name in installed_files(pid)


@bp.get("/api/packs/<pid>/files/<name>")
def packs_file(pid, name):
    if not _installed_item(pid, name):
        return _err("Ese archivo no existe.", 404)
    resp = send_file(_pack_dir(pid) / name, mimetype=MIME.get(Path(name).suffix.lower(), "application/octet-stream"), max_age=3600)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@bp.post("/api/packs/<pid>/items/<name>/import")
def packs_import(pid, name):
    if not _installed_item(pid, name):
        return _err("Ese archivo no existe.", 404)
    if _find(pid)["kind"] == "fonts":
        return _err("Las tipografías no se agregan a la biblioteca: se usan desde el editor de texto.")
    IMPORTS.mkdir(parents=True, exist_ok=True)
    dest = IMPORTS / f"pack_{pid}_{uuid.uuid4().hex[:8]}{Path(name).suffix.lower()}"
    shutil.copyfile(_pack_dir(pid) / name, dest)     # register_asset owns (and may convert) the copy; the pack keeps its file
    try:
        result = ingest.register_asset(Path(name).stem, dest, "upload", None, lambda *a, **k: None)
    except Exception:
        dest.unlink(missing_ok=True)
        return _err("No pude agregar ese archivo a la biblioteca.", 422)
    return jsonify({"asset_id": result["asset_id"]})


def register(app):
    if bp.name not in app.blueprints:
        app.register_blueprint(bp)
