"""AI provider keys in the system's secure store. Never written as plain text, never logged, never sent to the page.

Windows: DPAPI (CryptProtectData), so only this Windows user can read them back; the encrypted blobs live in
<storage>/assistant_keys.json. Linux: the Secret Service (GNOME Keyring, KWallet) through `secret-tool`, with the key
passed on stdin so it never shows in the process list. Without a secure store the key is refused, not saved."""
import base64
import ctypes
import json
import re
import shutil
import subprocess
import sys
import uuid

from . import config

PROVIDERS = ("claude", "openai", "gemini", "openrouter", "ollama", "lmstudio")
KEY_RE = re.compile(r"[\x21-\x7e]{8,400}")
SERVICE = "ClipForge Studio"


class StoreUnavailable(RuntimeError):
    """No secure store on this system; the message says what to install."""


def _check(provider, key=None):
    if provider not in PROVIDERS:
        raise ValueError("Proveedor desconocido.")
    if key is not None and not KEY_RE.fullmatch(key):
        raise ValueError("Esa clave no parece válida: pegala completa, sin espacios.")


def available():
    """(ok, reason): whether keys can be stored safely here."""
    if sys.platform == "win32":
        return True, ""
    if shutil.which("secret-tool"):
        return True, ""
    return False, "Para guardar la clave de forma segura instalá secret-tool (paquete libsecret-tools) y volvé a intentar."


# ---------- Windows: DPAPI ----------
class _Blob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data, protect):
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(data, len(data))
    src, out = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), _Blob()
    entropy = ctypes.create_string_buffer(SERVICE.encode(), len(SERVICE))
    ent = _Blob(len(SERVICE), ctypes.cast(entropy, ctypes.POINTER(ctypes.c_char)))
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    if protect:
        ok = fn(ctypes.byref(src), "ClipForge AI key", ctypes.byref(ent), None, None, 0x1, ctypes.byref(out))
    else:
        ok = fn(ctypes.byref(src), None, ctypes.byref(ent), None, None, 0x1, ctypes.byref(out))
    if not ok:
        raise OSError("DPAPI")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(out.pbData)


def _dpapi_path():
    return config.STORAGE / "assistant_keys.json"


def _dpapi_read():
    try:
        data = json.loads(_dpapi_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _dpapi_write(data):
    path = _dpapi_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".assistant_keys.{uuid.uuid4().hex[:8]}.tmp")
    try:
        tmp.write_text(json.dumps(data, sort_keys=True), encoding="utf-8")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


# ---------- Linux: Secret Service ----------
def _tool(*args, secret=None):
    exe = shutil.which("secret-tool")
    if not exe:
        raise StoreUnavailable(available()[1])
    return subprocess.run([exe, *args], input=secret, capture_output=True, text=True, timeout=15)


def _attrs(provider):
    return ["service", "clipforge-studio", "account", provider]


# ---------- public ----------
def set_key(provider, key):
    _check(provider, key)
    if sys.platform == "win32":
        data = _dpapi_read()
        data[provider] = base64.b64encode(_dpapi(key.encode(), True)).decode()
        _dpapi_write(data)
        return
    ok, why = available()
    if not ok:
        raise StoreUnavailable(why)
    p = _tool("store", f"--label={SERVICE} ({provider})", *_attrs(provider), secret=key)
    if p.returncode != 0:
        raise StoreUnavailable("No pude guardar la clave en el llavero del sistema. ¿Está desbloqueado?")


def get_key(provider):
    _check(provider)
    if sys.platform == "win32":
        blob = _dpapi_read().get(provider)
        if not isinstance(blob, str):
            return None
        try:
            key = _dpapi(base64.b64decode(blob, validate=True), False).decode()
        except (OSError, ValueError, UnicodeDecodeError):
            return None
        return key if KEY_RE.fullmatch(key) else None
    if not available()[0]:
        return None
    p = _tool("lookup", *_attrs(provider))
    key = (p.stdout or "").strip()
    return key if p.returncode == 0 and KEY_RE.fullmatch(key) else None


def has_key(provider):
    return get_key(provider) is not None


def delete_key(provider):
    _check(provider)
    if sys.platform == "win32":
        data = _dpapi_read()
        if data.pop(provider, None) is not None:
            _dpapi_write(data)
        return
    if available()[0]:
        _tool("clear", *_attrs(provider))
