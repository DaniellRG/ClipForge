"""In-app updates from GitHub Releases.

The editor asks for the latest release, downloads the setup .exe (Windows) or the .deb of the newest
linux-v* prerelease (Linux) as a cancellable job, verifies the SHA-256 published with the release and
runs the installer when the user agrees. The client never picks
a URL: downloads only come from the release the server itself fetched, over https from GitHub hosts.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import unquote, urlparse

from flask import Blueprint, jsonify, request

from .config import TEMP
from .jobs import get_job, start_job
from .version import __version__

bp = Blueprint("updates", __name__)

FEED_URL = "https://api.github.com/repos/DaniellRG/ClipForge/releases/latest"
# Linux packages ship as linux-v* prereleases that never become "latest", so Linux reads the release list.
LINUX_FEED_URL = "https://api.github.com/repos/DaniellRG/ClipForge/releases?per_page=30"
LINUX_TAG_PREFIX = "linux-v"
# Release assets are served from github.com and redirected to GitHub's asset CDNs.
ALLOWED_HOSTS = {"github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com"}
FEED_HOSTS = ALLOWED_HOSTS | {"api.github.com"}
# On github.com only this repository's release downloads are accepted; the asset CDNs are only reached by redirect.
REPO_DOWNLOAD_PREFIX = "/DaniellRG/ClipForge/releases/download/"
CACHE_SECONDS = 300
TIMEOUT = 8
MAX_FEED_BYTES = 2 * 1024 * 1024
MAX_NOTES_CHARS = 20000
INSTALLER_ARGS = ["/SILENT", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS", "/RELAUNCH=1"]
# Linux: pkexec shows the desktop password prompt for apt; without it the package opens in the software
# installer. "$1" is the verified .deb, passed as an argument (never interpolated into the script).
LINUX_INSTALL = 'if command -v pkexec >/dev/null 2>&1; then pkexec apt-get install -y "$1"; else xdg-open "$1"; exit 0; fi'
LINUX_RELAUNCH = "; setsid clipforge-studio >/dev/null 2>&1 &"
# Universal Linux package (any distro): install.sh put the app in a per-user folder, so updating needs no root.
# "$1" is the verified .tar.gz and "$2" the install folder, both passed as arguments.
TARBALL_SUFFIX = "-linux-x86_64.tar.gz"
TARBALL_MARKER = ".clipforge-tarball"
LINUX_TARBALL_UPDATE = ('set -e; t="$(mktemp -d)"; trap \'rm -rf "$t"\' EXIT; tar -xzf "$1" -C "$t"; '
                        'sh "$t/ClipForgeStudio-linux/install.sh" --prefix "$2" --quiet')
LINUX_TARBALL_RELAUNCH = '; setsid "$2/ClipForgeStudio" >/dev/null 2>&1 &'

_lock = threading.RLock()
_DOWNLOAD_LOCK = threading.Lock()   # one update download at a time, without holding the render/export job lock
_state = {"key": None, "checked": 0.0, "release": None, "ready": None, "ready_sha": None, "pending": None,
          "relaunch": False, "job": None}


def reset_state():
    with _lock:
        _state.update(key=None, checked=0.0, release=None, ready=None, ready_sha=None, pending=None,
                      relaunch=False, job=None)


def _is_linux():
    return sys.platform.startswith("linux")


def _tarball_install_dir():
    """The per-user folder of a universal-package install (install.sh leaves a marker there), else None."""
    if not _is_linux():
        return None
    home = Path(sys.executable).resolve().parent
    return home if (home / TARBALL_MARKER).is_file() else None


# ---------- versions ----------
_VERSION_RE = re.compile(r"v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+.*)?")


def parse_version(text):
    """(major, minor, patch, is_final) or None. A pre-release sorts below its own final release."""
    m = _VERSION_RE.fullmatch((text or "").strip())
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), int(m.group(3)), 0 if m.group(4) else 1


def is_newer(remote, local):
    a, b = parse_version(remote), parse_version(local)
    return bool(a and b and a > b)


# ---------- network ----------
def _feed_override():
    return (os.environ.get("CLIPFORGE_UPDATE_FEED") or "").strip() or None


def _is_dry_run():
    return os.environ.get("CLIPFORGE_UPDATE_DRY_RUN") == "1"


def _https_host(url, hosts):
    """Parsed url when it is https on one of hosts with no credentials, default port and no backslash tricks."""
    try:
        if "\\" in (url or ""):
            return None
        p = urlparse(url or "")
        ok = p.scheme == "https" and (p.hostname or "") in hosts and p.username is None and p.password is None and p.port in (None, 443)
        return p if ok else None
    except ValueError:
        return None


def is_allowed_download_url(url):
    """https on a GitHub host; on github.com, only this repository's release downloads."""
    p = _https_host(url, ALLOWED_HOSTS)
    if not p:
        return False
    if p.hostname != "github.com":
        return True
    path = unquote(p.path)
    if "%" in path or not p.path.startswith(REPO_DOWNLOAD_PREFIX) or not path.startswith(REPO_DOWNLOAD_PREFIX):
        return False
    return all(part not in ("", ".", "..") for part in path[len(REPO_DOWNLOAD_PREFIX):].split("/"))


def _same_origin_as_override(url):
    override = _feed_override()
    if not override:
        return False
    a, b = urlparse(url or ""), urlparse(override)
    return bool(a.scheme in ("http", "https") and a.scheme == b.scheme and a.netloc == b.netloc and a.username is None)


def _feed_allowed(url):
    """Where the release feed (and its redirects) may live: GitHub's API hosts, or the configured test/mirror feed."""
    return bool(_https_host(url, FEED_HOSTS)) or _same_origin_as_override(url)


def _download_allowed(url):
    """The allow-list, plus the feed's own origin when a test/mirror feed is configured through the environment."""
    return is_allowed_download_url(url) or _same_origin_as_override(url)


def _redirect_handler(is_allowed):
    class Checked(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            if not is_allowed(newurl):
                raise urllib.error.URLError("Redirección a un sitio no permitido.")
            return super().redirect_request(req, fp, code, msg, headers, newurl)
    return Checked


_HEADERS = {"User-Agent": "ClipForgeStudio-Updater", "Accept": "application/vnd.github+json, application/octet-stream, */*"}


def _http_get(url, timeout=TIMEOUT, limit=MAX_FEED_BYTES):
    """Small GET (feed / hash file) with a timeout and a size cap."""
    req = urllib.request.Request(url, headers=_HEADERS)
    with urllib.request.build_opener(_redirect_handler(_feed_allowed)).open(req, timeout=timeout) as resp:
        data = resp.read(limit + 1)
    if len(data) > limit:
        raise ValueError("response too large")
    return data


def _open(url, timeout=TIMEOUT):
    """Open a release asset; every redirect hop is checked against the allow-list."""
    if not _download_allowed(url):
        raise RuntimeError("La descarga no viene de un sitio permitido.")
    opener = urllib.request.build_opener(_redirect_handler(_download_allowed))
    return opener.open(urllib.request.Request(url, headers=_HEADERS), timeout=timeout)


# ---------- release feed ----------
def _release_version(tag, linux):
    tag = str(tag or "").strip()
    if linux:
        if not tag.lower().startswith(LINUX_TAG_PREFIX):
            return None
        version = tag[len(LINUX_TAG_PREFIX):]
    else:
        version = tag[1:] if tag[:1] in "vV" else tag
    return version if parse_version(version) else None


def _pick_installer(assets, linux, tarball=False):
    if tarball:
        found = [a for a in assets if a["name"].lower().endswith(TARBALL_SUFFIX)]
    elif linux:
        found = [a for a in assets if a["name"].lower().endswith("_amd64.deb")]
    else:
        found = [a for a in assets if a["name"].lower().endswith(".exe")]
        found.sort(key=lambda a: "setup" not in a["name"].lower())
    return found[0] if found else None


def _parse_release(data, linux=False, tarball=False):
    """The installable release for this platform. A list (GitHub's /releases) yields its newest match.
    tarball: a universal-package install, which only takes releases that ship the .tar.gz."""
    if isinstance(data, list):
        parsed = [r for r in (_parse_release(d, linux, tarball) for d in data) if r]
        return max(parsed, key=lambda r: parse_version(r["version"]), default=None)
    if not isinstance(data, dict) or data.get("draft"):
        return None
    version = _release_version(data.get("tag_name"), linux)
    if not version:
        return None
    assets = [a for a in (data.get("assets") or []) if isinstance(a, dict) and isinstance(a.get("name"), str)]
    setup = _pick_installer(assets, linux, tarball)
    if not setup or not is_installable_url(setup.get("browser_download_url")):
        return None
    hash_asset = next((a for a in assets if a["name"].lower() == setup["name"].lower() + ".sha256"), None) \
        or next((a for a in assets if a["name"].lower().endswith(".sha256")), None)
    notes = str(data.get("body") or "")[:MAX_NOTES_CHARS]
    m = re.search(r"sha256:\s*([0-9a-fA-F]{64})\b", notes)
    d = re.fullmatch(r"sha256:([0-9a-fA-F]{64})", str(setup.get("digest") or ""))   # GitHub's own asset digest
    return {
        "version": version,
        "notes": notes,
        "name": setup["name"],
        "url": setup["browser_download_url"],
        "size": int(setup["size"]) if isinstance(setup.get("size"), int) else None,
        "sha_url": hash_asset.get("browser_download_url") if hash_asset else None,
        "sha_body": m.group(1).lower() if m else None,
        "sha_digest": d.group(1).lower() if d else None,
    }


def is_installable_url(url):
    return isinstance(url, str) and _download_allowed(url)


UNREACHABLE = object()   # the feed could not be fetched or read (distinct from "no newer release")


def _latest_release(force=False):
    """Parsed latest release, None when there is none for this platform, or UNREACHABLE when the feed
    could not be fetched or parsed. Cached briefly; failures are not cached."""
    linux = _is_linux()
    tarball = _tarball_install_dir() is not None
    url = _feed_override() or (LINUX_FEED_URL if linux else FEED_URL)
    key = (url, linux, tarball)
    with _lock:
        if not force and _state["key"] == key and time.monotonic() - _state["checked"] < CACHE_SECONDS:
            return _state["release"]
    try:
        release = _parse_release(json.loads(_http_get(url)), linux, tarball)
    except Exception:
        return UNREACHABLE
    with _lock:
        _state.update(key=key, checked=time.monotonic(), release=release)
    return release


def _check(force=False):
    if not getattr(sys, "frozen", False) and not _feed_override():
        return {"available": False, "reason": "dev", "current": __version__}, None
    release = _latest_release(force)
    if release is UNREACHABLE:   # offline, blocked, or HTTPS failing: not "up to date"
        return {"available": False, "reason": "unreachable", "current": __version__}, None
    if not release or not is_newer(release["version"], __version__):
        return {"available": False, "current": __version__}, None
    return {"available": True, "version": release["version"], "notes": release["notes"],
            "size": release["size"], "current": __version__,
            "platform": "linux" if _is_linux() else "windows",
            "needs_password": _is_linux() and _tarball_install_dir() is None}, release


@bp.get("/api/update/check")
def check():
    return jsonify(_check(force=request.args.get("force") == "1")[0])


# ---------- download ----------
def _update_dir():
    return TEMP / "update"


def ready_installer():
    with _lock:
        ready = _state["ready"]
    return ready if ready and ready.is_file() else None


def _expected_sha256(release):
    if release["sha_url"]:
        if not _download_allowed(release["sha_url"]):
            raise RuntimeError("El archivo de verificación no viene de un sitio permitido.")
        with _open(release["sha_url"]) as resp:
            text = resp.read(4096).decode("utf-8", "ignore")
        m = re.search(r"\b[0-9a-fA-F]{64}\b", text)
        if m:
            return m.group(0).lower()
    if release["sha_body"]:
        return release["sha_body"]
    if release.get("sha_digest"):
        return release["sha_digest"]
    raise RuntimeError("Esta versión no publica una suma SHA-256, así que no se puede verificar la descarga.")


def _stream_to_file(resp, dest, size, upd):
    """Write the response to dest, reporting progress; returns the SHA-256 hex digest."""
    digest = hashlib.sha256()
    total = size or int(resp.headers.get("Content-Length") or 0) or None
    done = 0
    with open(dest, "wb") as f:
        while True:
            chunk = resp.read(256 * 1024)
            if not chunk:
                break
            f.write(chunk)
            digest.update(chunk)
            done += len(chunk)
            if total:
                upd(2 + 97 * min(1.0, done / total), f"Descargando… {done / 1048576:.0f} de {total / 1048576:.0f} MB")
            else:
                upd(None, f"Descargando… {done / 1048576:.0f} MB")
    return digest.hexdigest()


def _file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _remove(path):
    try:
        Path(path).unlink()
    except OSError:
        pass


def _download_job(release, upd):
    folder = _update_dir()
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.iterdir():                       # leftovers of earlier attempts
        if old.is_file():
            _remove(old)
    with _lock:
        _state["ready"] = _state["ready_sha"] = None
    safe = re.sub(r"[^0-9A-Za-z._-]", "_", release["version"])
    lower = release["name"].lower()
    final = folder / (f"ClipForgeStudio_{safe}_amd64.deb" if lower.endswith(".deb")
                      else f"ClipForgeStudio-{safe}{TARBALL_SUFFIX}" if lower.endswith(TARBALL_SUFFIX)
                      else f"ClipForgeStudio-Setup-{safe}.exe")
    part = final.with_name(final.name + ".part")
    try:
        if not _download_allowed(release["url"]):
            raise RuntimeError("La descarga no viene de un sitio permitido.")
        upd(1, "Preparando la descarga…")
        expected = _expected_sha256(release)
        with _open(release["url"]) as resp:
            actual = _stream_to_file(resp, part, release["size"], upd)
        if actual != expected:
            raise RuntimeError("La suma SHA-256 de la descarga no coincide con la publicada. Se descartó el archivo.")
        os.replace(part, final)
    except BaseException:
        _remove(part)
        _remove(final)
        raise
    with _lock:
        _state["ready"], _state["ready_sha"] = final, actual
    return {"version": release["version"]}


@bp.post("/api/update/download")
def download():
    _, release = _check()
    if not release:
        return jsonify({"error": "No hay una actualización disponible."}), 409
    with _lock:
        running = _state["job"] and get_job(_state["job"])
        if running and running["status"] in ("queued", "running"):
            return jsonify({"job_id": running["id"]})
        jid = start_job("update", lambda upd: _download_job(release, upd), lock=_DOWNLOAD_LOCK)
        _state["job"] = jid
    return jsonify({"job_id": jid})


# ---------- apply ----------
def _spawn(cmd):
    if os.name == "nt":
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        subprocess.Popen(cmd, close_fds=True, creationflags=flags)
    else:                                            # own session: survives the app exiting
        subprocess.Popen(cmd, close_fds=True, start_new_session=True)


def _installer_cmd(path, relaunch):
    if str(path).lower().endswith(TARBALL_SUFFIX):
        home = _tarball_install_dir()
        if home is None:
            raise RuntimeError("No se encontró la carpeta de instalación de ClipForge Studio.")
        return ["sh", "-c", LINUX_TARBALL_UPDATE + (LINUX_TARBALL_RELAUNCH if relaunch else ""), "clipforge-update",
                str(path), str(home)]
    if str(path).lower().endswith(".deb"):
        return ["sh", "-c", LINUX_INSTALL + (LINUX_RELAUNCH if relaunch else ""), "clipforge-update", str(path)]
    return [str(path)] + INSTALLER_ARGS


def _close_app():
    """Ask the desktop window to close. False when this run has no window (browser / development)."""
    from . import desktop
    return desktop.request_shutdown()


def run_pending_installer():
    """Run the installer chosen with 'now' or 'later'. Called once the app has released its files."""
    with _lock:
        path, _state["pending"] = _state["pending"], None
        relaunch, _state["relaunch"] = _state["relaunch"], False
        expected = _state["ready_sha"]
    if not path or _is_dry_run() or not Path(path).is_file():
        return False
    if not expected or _file_sha256(path) != expected:     # swapped or damaged since the verified download
        _remove(path)
        with _lock:
            _state["ready"] = _state["ready_sha"] = None
        return False
    _spawn(_installer_cmd(path, relaunch))
    return True


@bp.post("/api/update/apply")
def apply_update():
    body = request.get_json(silent=True)
    when = body.get("when") if isinstance(body, dict) else None
    if when not in ("now", "later"):
        return jsonify({"error": "Indicá si actualizar ahora o después."}), 400
    path = ready_installer()
    if not path:
        return jsonify({"error": "Todavía no hay una actualización descargada."}), 409
    if _is_dry_run():
        return jsonify({"ok": True, "when": when, "dry_run": True})
    with _lock:
        _state["pending"] = path
        _state["relaunch"] = when == "now"
    if when == "now" and not _close_app():
        run_pending_installer()                      # no window to wait for: the installer closes the app itself
    return jsonify({"ok": True, "when": when})


def register(app):
    """Attach the blueprint once (the app-wide local-origin guard covers it)."""
    if bp.name not in app.blueprints:
        app.register_blueprint(bp)
