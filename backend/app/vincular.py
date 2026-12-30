"""Local publishing outbox for authorized YouTube channels and Facebook Pages."""
import base64
import hashlib
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from contextlib import closing, contextmanager
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from flask import Blueprint, jsonify, request

from . import secret_store as vault
from . import social_transport
from .config import EXPORTS, STORAGE
from .db import one

api = Blueprint("vincular", __name__, url_prefix="/api/vincular")
ROOT = STORAGE / "vincular"
lock = threading.RLock()
pending = {}
worker = None
callback_server = None
callback_error = ""
CALLBACK_HOST = "127.0.0.1"
CALLBACK_HOSTS = ("127.0.0.1", "localhost")
DEST_RE = re.compile(r"(youtube|facebook):([A-Za-z0-9_-]{1,128})\Z")
IANA_AREA_RE = re.compile(
    r"(?:Africa|America|Antarctica|Arctic|Asia|Atlantic|Australia|Europe|Indian|Pacific|Etc)"
    r"/[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+)?\Z"
)
STATUS_VALUES = ("queued", "sending", "accepted", "unknown", "failed", "cancelled")
PROVIDER_LABELS = {"youtube": "YouTube", "facebook": "Facebook"}


def _validate_time_zone(zone_name):
    if not isinstance(zone_name, str) or not zone_name or len(zone_name) > 80:
        raise ValueError("La fecha y la zona horaria no son válidas.")
    if zone_name in ("UTC", "Etc/UTC"):
        return
    try:
        ZoneInfo(zone_name)
    except ZoneInfoNotFoundError:
        # Windows Python ships without IANA tzdata unless the `tzdata` package is installed.
        # Keep strict ZoneInfo validation whenever the database exists; otherwise validate the
        # IANA area/location shape while still relying on the explicit offset in `when`.
        if available_timezones() or not IANA_AREA_RE.fullmatch(zone_name):
            raise ValueError("La fecha y la zona horaria no son válidas.") from None


def callback_port():
    raw = os.getenv("CLIPFORGE_SOCIAL_CALLBACK_PORT", "8765")
    if not raw.isdecimal() or not 1024 <= int(raw) <= 65535:
        raise ValueError("El puerto local de Vincular no es válido.")
    return int(raw)


def callback_uri(provider):
    return f"http://{CALLBACK_HOST}:{callback_port()}/oauth/{provider}/callback"


def provider_configured(provider):
    return provider in ("youtube", "facebook") and social_transport.configured(provider) and vault.available()[0]


@contextmanager
def database():
    ROOT.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(ROOT / "outbox.sqlite", timeout=15)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=15000")
        db.execute("""CREATE TABLE IF NOT EXISTS links(
            dest TEXT PRIMARY KEY, provider TEXT NOT NULL, account_id TEXT NOT NULL,
            name TEXT NOT NULL, linked_at REAL NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS jobs(
            export INTEGER NOT NULL, dest TEXT NOT NULL, name TEXT NOT NULL,
            metadata TEXT NOT NULL, due REAL NOT NULL, time_zone TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL CHECK(status IN ('queued','sending','accepted','unknown','failed','cancelled')),
            remote TEXT, error TEXT, PRIMARY KEY(export,dest))""")
        _migrate_database(db)
        db.commit()
        yield db


def _migrate_database(db):
    """Add columns when an earlier local preview of Vincular left its outbox behind."""
    link_columns = {row[1] for row in db.execute("PRAGMA table_info(links)")}
    if "provider" not in link_columns:
        db.execute("ALTER TABLE links ADD COLUMN provider TEXT NOT NULL DEFAULT ''")
    if "account_id" not in link_columns:
        db.execute("ALTER TABLE links ADD COLUMN account_id TEXT NOT NULL DEFAULT ''")
    if "linked_at" not in link_columns:
        db.execute("ALTER TABLE links ADD COLUMN linked_at REAL NOT NULL DEFAULT 0")
    db.execute("UPDATE links SET provider=substr(dest,1,instr(dest,':')-1), account_id=substr(dest,instr(dest,':')+1) WHERE provider='' OR account_id=''")
    job_columns = {row[1] for row in db.execute("PRAGMA table_info(jobs)")}
    if "time_zone" not in job_columns:
        db.execute("ALTER TABLE jobs ADD COLUMN time_zone TEXT NOT NULL DEFAULT ''")
    if "error" not in job_columns:
        db.execute("ALTER TABLE jobs ADD COLUMN error TEXT")


def store(dest, data):
    if not DEST_RE.fullmatch(dest) or not isinstance(data, dict):
        raise ValueError("La cuenta vinculada no es válida.")
    vault.set_named_secret("vincular:" + dest, json.dumps(data, separators=(",", ":")))


def lookup(dest):
    if not DEST_RE.fullmatch(dest):
        return None
    raw = vault.get_named_secret("vincular:" + dest)
    if not raw:
        return None
    try:
        value = json.loads(raw)
        return value if isinstance(value, dict) else None
    except (TypeError, ValueError):
        return None


def forget(dest):
    if not DEST_RE.fullmatch(dest):
        raise ValueError("La cuenta vinculada no es válida.")
    vault.delete_named_secret("vincular:" + dest)


def exchange(provider, code, verifier, redirect_uri):
    """Provider seam kept small so tests can replace OAuth exchange without network access."""
    return social_transport.exchange(provider, code, verifier, redirect_uri)


def upload(dest, token, path, metadata):
    """Provider seam kept small so tests can use a local fake without network access."""
    return social_transport.upload(dest, token, path, metadata)


def _prune_pending(now=None):
    cutoff = time.monotonic() if now is None else now
    for key, item in list(pending.items()):
        if item[0] <= cutoff:
            del pending[key]


def _oauth_handler():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            raw_host = (self.headers.get("Host") or "").strip().lower()
            host_name = raw_host.split(":", 1)[0]
            parsed = urlparse(self.path)
            match = re.fullmatch(r"/oauth/(youtube|facebook)/callback", parsed.path)
            params = parse_qs(parsed.query, keep_blank_values=True)
            try:
                if host_name not in CALLBACK_HOSTS:
                    raise ValueError()
                if not match or "error" in params or "code" not in params or "state" not in params:
                    raise ValueError()
                finish_authorization(match.group(1), params["code"][0], params["state"][0])
                body = "Vinculación completada. Puedes cerrar esta ventana y volver a ClipForge."
            except Exception:
                body = "No se pudo completar la vinculación. Vuelve a ClipForge e intenta otra vez."
                self.send_response(400)
            else:
                self.send_response(200)
            encoded = (
                "<!doctype html><html lang='es'><meta charset='utf-8'><title>ClipForge</title>"
                "<body><p>" + body + "</p></body></html>"
            ).encode("utf-8")
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def log_message(self, *_args):
            return  # OAuth codes and state must never reach a log.

    return Handler


def start_callback_server():
    global callback_server, callback_error
    with lock:
        if callback_server is not None:
            return True
        try:
            callback_server = ThreadingHTTPServer((CALLBACK_HOST, callback_port()), _oauth_handler())
            callback_server.daemon_threads = True
            threading.Thread(target=callback_server.serve_forever, name="clipforge-oauth-callback", daemon=True).start()
            callback_error = ""
            return True
        except (OSError, ValueError):
            callback_server = None
            callback_error = "No se pudo abrir el puerto local de OAuth. Cierra otra app que lo use o configura CLIPFORGE_SOCIAL_CALLBACK_PORT."
            return False


def finish_authorization(provider, code, state):
    if provider not in ("youtube", "facebook"):
        raise ValueError("Proveedor no disponible.")
    with lock:
        _prune_pending()
        if not isinstance(state, str) or not 16 <= len(state) <= 256:
            raise ValueError("La autorización venció o no coincide.")
        item = pending.get(state)
        if not item or item[1] != provider or not isinstance(code, str) or not 1 <= len(code) <= 4096:
            raise ValueError("La autorización venció o no coincide.")
        del pending[state]  # consume state before making any provider request
    _, _, verifier, redirect = item
    accounts = exchange(provider, code, verifier, redirect)
    if not isinstance(accounts, list) or not accounts or len(accounts) > 100:
        raise ValueError("El proveedor no devolvió cuentas autorizadas.")
    prepared = []
    for account in accounts:
        if not isinstance(account, dict):
            raise ValueError("La cuenta autorizada no es válida.")
        account_id, name, token = account.get("id"), account.get("name"), account.get("token")
        if (
            not isinstance(account_id, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", account_id)
            or not isinstance(name, str)
            or not name.strip()
            or len(name) > 255
            or not isinstance(token, dict)
            or not isinstance(token.get("access_token"), str)
            or len(token["access_token"]) < 8
        ):
            raise ValueError("La cuenta autorizada no es válida.")
        dest = provider + ":" + account_id
        previous = lookup(dest)
        if not token.get("refresh_token") and previous and previous.get("refresh_token"):
            token["refresh_token"] = previous["refresh_token"]
        prepared.append((dest, name.strip(), token, account_id))
    with lock, database() as db:
        for dest, name, token, account_id in prepared:
            store(dest, token)
            db.execute(
                "INSERT OR REPLACE INTO links(dest,provider,account_id,name,linked_at) VALUES(?,?,?,?,?)",
                (dest, provider, account_id, name, time.time()),
            )
    return len(prepared)


def video(export_id):
    row = one("SELECT file_path FROM exports WHERE id=?", (export_id,))
    root = EXPORTS.resolve()
    if row and isinstance(row.get("file_path"), str):
        path = Path(row["file_path"]).resolve(strict=True)
        if path.parent == root and path.suffix.lower() == ".mp4" and path.is_file():
            return path
    raise ValueError("El video exportado no está disponible.")


def fingerprint(path):
    stat = path.stat()
    return [path.name, stat.st_size, stat.st_mtime_ns]


def enqueue(db, data):
    export_id, destinations = data.get("export"), data.get("destinations")
    title, description = data.get("title"), data.get("description", "")
    privacy, confirmed = data.get("privacy", "private"), data.get("confirmed")
    if confirmed is not True:
        raise ValueError("Debes confirmar explícitamente el envío antes de publicarlo.")
    if type(export_id) is not int or export_id < 1:
        raise ValueError("Selecciona una exportación válida.")
    if (
        not isinstance(destinations, list)
        or not 1 <= len(destinations) <= 100
        or any(not isinstance(dest, str) or not DEST_RE.fullmatch(dest) for dest in destinations)
        or len(set(destinations)) != len(destinations)
    ):
        raise ValueError("Revisa los destinos seleccionados: no pueden repetirse.")
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= social_transport.YT_MAX_TITLE_CHARS:
        raise ValueError(f"El título debe tener entre 1 y {social_transport.YT_MAX_TITLE_CHARS} caracteres.")
    if "\r" in title or "\n" in title:
        raise ValueError("El título debe ocupar una sola línea.")
    if not isinstance(description, str) or len(description) > 5000:
        raise ValueError("La descripción no puede superar los 5000 caracteres.")
    if privacy not in ("private", "unlisted", "public"):
        raise ValueError("La privacidad seleccionada no es válida.")
    trimmed_title = title.strip()
    if any(dest.startswith("youtube:") for dest in destinations):
        if len(description.encode("utf-8")) > social_transport.YT_MAX_DESCRIPTION_BYTES:
            raise ValueError(f"La descripción de YouTube no puede superar los {social_transport.YT_MAX_DESCRIPTION_BYTES} bytes.")
        if "<" in trimmed_title or ">" in trimmed_title or "<" in description or ">" in description:
            raise ValueError("En YouTube el título y la descripción no pueden contener < ni >.")
    links = dict(db.execute("SELECT dest,name FROM links"))
    if any(dest not in links for dest in destinations):
        raise ValueError("Vuelve a vincular una de las cuentas seleccionadas.")
    due, zone_name = time.time(), ""
    if data.get("when") is not None:
        when, zone_name = data.get("when"), data.get("timeZone")
        if not isinstance(when, str) or not isinstance(zone_name, str) or not zone_name or len(zone_name) > 80:
            raise ValueError("La fecha y la zona horaria no son válidas.")
        try:
            scheduled = datetime.fromisoformat(when.replace("Z", "+00:00"))
        except (TypeError, ValueError):
            raise ValueError("La fecha y la zona horaria no son válidas.") from None
        _validate_time_zone(zone_name)
        if not scheduled.tzinfo or scheduled.timestamp() <= time.time():
            raise ValueError("El horario debe incluir una zona y estar en el futuro.")
        due = scheduled.timestamp()
    details = {
        "title": trimmed_title,
        "description": description,
        "privacy": privacy,
        "file": fingerprint(video(export_id)),
    }
    for dest in destinations:
        db.execute(
            "INSERT INTO jobs(export,dest,name,metadata,due,time_zone,status,remote,error) VALUES(?,?,?,?,?,?,'queued',NULL,NULL)",
            (export_id, dest, links[dest], json.dumps(details, ensure_ascii=False), due, zone_name),
        )
    return {"queued": len(destinations)}


def state():
    providers = {}
    for name in ("youtube", "facebook"):
        ready = provider_configured(name)
        providers[name] = {
            "configured": ready,
            "mode": "live" if ready else "not_configured",
            "missing_env": social_transport.missing_env(name),
            "redirect_uri": callback_uri(name),
        }
    with database() as db:
        links = [dict(row) for row in db.execute(
            "SELECT dest,provider,account_id,name,linked_at FROM links ORDER BY provider,name COLLATE NOCASE"
        )]
        jobs = [dict(row) for row in db.execute(
            "SELECT export,dest,name,due,time_zone,status,remote,error FROM jobs ORDER BY rowid"
        )]
    return {
        "providers": providers,
        "secure_storage": vault.available()[0],
        "show_hint": not (ROOT / "hint-seen").exists(),
        "limits": {
            "youtube_title_max": social_transport.YT_MAX_TITLE_CHARS,
            "youtube_description_max_bytes": social_transport.YT_MAX_DESCRIPTION_BYTES,
            "facebook_direct_max_bytes": social_transport.FB_DIRECT_MAX_BYTES,
        },
        "links": links,
        "jobs": jobs,
    }


@api.post("/<action>")
def handle(action):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Los datos enviados no son válidos."}), 400
    try:
        if action == "state":
            return jsonify(state())
        if action == "hint-seen":
            ROOT.mkdir(parents=True, exist_ok=True)
            (ROOT / "hint-seen").touch(exist_ok=True)
            return jsonify({"ok": True})
        if action == "connect":
            provider = data.get("provider")
            if provider not in ("youtube", "facebook") or not provider_configured(provider):
                return jsonify({"error": "Configura la app OAuth y el llavero del sistema antes de vincular cuentas."}), 503
            with lock:
                _prune_pending()
                if len(pending) >= 8 or not start_callback_server():
                    return jsonify({"error": callback_error or "Hay demasiadas vinculaciones pendientes."}), 503
                now = time.monotonic()
                state_value, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
                challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
                redirect = callback_uri(provider)
                pending[state_value] = (now + 300, provider, verifier, redirect)
            url = social_transport.authorization_url(provider, state_value, challenge, redirect)
            return jsonify({"url": url})
        if action == "publish":
            destinations = data.get("destinations")
            if isinstance(destinations, list):
                needed = []
                for dest in destinations:
                    if isinstance(dest, str) and DEST_RE.fullmatch(dest):
                        provider = dest.split(":", 1)[0]
                        if provider not in needed:
                            needed.append(provider)
                unconfigured = [PROVIDER_LABELS[p] for p in needed if not provider_configured(p)]
                if unconfigured:
                    names = " y ".join(unconfigured)
                    return jsonify({"error": f"Configura OAuth y el llavero del sistema para {names} antes de publicar."}), 503
            elif not provider_configured("youtube") and not provider_configured("facebook"):
                return jsonify({"error": "Configura OAuth y el llavero del sistema antes de publicar."}), 503
            with lock, database() as db:
                return jsonify(enqueue(db, data))
        if action == "disconnect":
            dest = data.get("dest")
            if not isinstance(dest, str) or not DEST_RE.fullmatch(dest):
                raise ValueError("La cuenta no es válida.")
            with lock, database() as db:
                if not db.execute("DELETE FROM links WHERE dest=?", (dest,)).rowcount:
                    return jsonify({"error": "La cuenta ya no está vinculada."}), 404
                db.execute(
                    "UPDATE jobs SET status='cancelled',error=? WHERE dest=? AND status='queued'",
                    ("Cuenta desvinculada antes del envío.", dest),
                )
                forget(dest)
            return jsonify({"ok": True})
        if action == "cancel":
            export_id, dest = data.get("export"), data.get("dest")
            with lock, database() as db:
                changed = db.execute(
                    "UPDATE jobs SET status='cancelled',error=? WHERE export=? AND dest=? AND status='queued'",
                    ("Cancelado por el usuario.", export_id, dest),
                ).rowcount
            if not changed:
                return jsonify({"error": "Ese envío ya empezó o terminó."}), 409
            return jsonify({"ok": True})
        return jsonify({"error": "Acción no disponible."}), 404
    except sqlite3.IntegrityError:
        return jsonify({"error": "Ya hay un envío para este video y destino. Revisa el historial."}), 409
    except ValueError as exc:
        return jsonify({"error": str(exc) or "Revisa los datos ingresados."}), 400
    except (OSError, KeyError):
        return jsonify({"error": "Revisa los datos, el archivo y la autorización. Si venció, vuelve a vincular."}), 400


def tick():
    while True:
        with lock, database() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT rowid,* FROM jobs WHERE status='queued' AND due<=? ORDER BY due,rowid LIMIT 1",
                (time.time(),),
            ).fetchone()
            if not row:
                return
            if not db.execute("UPDATE jobs SET status='sending' WHERE rowid=? AND status='queued'", (row["rowid"],)).rowcount:
                continue
        status, remote, error = "failed", None, None
        try:
            path = video(row["export"])
            details = json.loads(row["metadata"])
            if fingerprint(path) != details["file"]:
                raise ValueError("El archivo cambió después de confirmar el envío.")
            token = lookup(row["dest"])
            if not token:
                raise ValueError("Vuelve a vincular la cuenta.")
            original_token = json.dumps(token, sort_keys=True)
            try:
                remote = upload(row["dest"], token, path, details)
                if json.dumps(token, sort_keys=True) != original_token:
                    with lock, database() as db:
                        # Never restore a token if the user disconnected this destination mid-upload.
                        if db.execute("SELECT 1 FROM links WHERE dest=?", (row["dest"],)).fetchone():
                            store(row["dest"], token)
                status = "accepted"
            except TimeoutError:
                status, error = "unknown", "El proveedor no confirmó el resultado; el envío no se repetirá automáticamente."
        except Exception as exc:
            if status != "unknown":
                error = str(exc) if isinstance(exc, ValueError) else "El proveedor no pudo aceptar el video. No se guardaron detalles sensibles."
        with database() as db:
            db.execute(
                "UPDATE jobs SET status=?,remote=?,error=? WHERE rowid=?",
                (status, remote, error, row["rowid"]),
            )


def run():
    while True:
        try:
            tick()
        except Exception:
            pass  # outbox storage must not stop local editing or export
        time.sleep(10)


def start():
    global worker
    with lock:
        try:
            with database() as db:
                db.execute(
                    "UPDATE jobs SET status='unknown',error=? WHERE status='sending'",
                    ("ClipForge se cerró durante el envío; revisa la cuenta antes de volver a publicar.",),
                )
        except Exception:
            pass  # local exports and editing must still start when the social outbox is unavailable
        if worker is None or not worker.is_alive():
            worker = threading.Thread(target=run, name="clipforge-vincular-outbox", daemon=True)
            worker.start()
