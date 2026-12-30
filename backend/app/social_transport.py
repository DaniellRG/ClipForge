"""Official provider transport for local OAuth and video upload operations.

All provider calls use fixed HTTPS hosts with redirects disabled. Credentials are supplied
by the app owner through process environment variables; user tokens are kept exclusively
in secret_store, never here and never in logs.
"""
import json
import os
import re
import ssl
import time
from http.client import HTTPSConnection
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


YT_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
YT_TOKEN = "https://oauth2.googleapis.com/token"
YT_API = "https://www.googleapis.com/youtube/v3"
YT_UPLOAD = "https://www.googleapis.com/upload/youtube/v3/videos"
FB_AUTH = "https://www.facebook.com/{version}/dialog/oauth"
FB_GRAPH = "https://graph.facebook.com/{version}"
FB_VIDEO = "https://graph-video.facebook.com/{version}"
YT_SCOPES = (
    "https://www.googleapis.com/auth/youtube.upload "
    "https://www.googleapis.com/auth/youtube.readonly"
)
# Official Meta Pages Video API requires pages_manage_posts and publish_video alongside
# pages_show_list and pages_read_engagement for /{page_id}/videos publishing.
FB_SCOPES = "pages_show_list,pages_read_engagement,pages_manage_posts,publish_video"

YT_MAX_TITLE_CHARS = 100
YT_MAX_DESCRIPTION_BYTES = 5000
# Meta direct multipart `source` upload limit is 1 GB (larger files require the 3-step Resumable Upload API).
FB_DIRECT_MAX_BYTES = 1024 * 1024 * 1024
MAX_PAGES = 5

ALLOWED_UPLOAD_HOSTS = ("www.googleapis.com", "youtube.googleapis.com", "graph-video.facebook.com")
ALLOWED_FB_GRAPH_HOST = "graph.facebook.com"
PROVIDER_ENV = {
    "youtube": ("CLIPFORGE_YOUTUBE_CLIENT_ID", "CLIPFORGE_YOUTUBE_CLIENT_SECRET"),
    "facebook": ("CLIPFORGE_FACEBOOK_APP_ID", "CLIPFORGE_FACEBOOK_APP_SECRET"),
}


class _NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise RuntimeError("El proveedor intentó redirigir la solicitud.")


_OPENER = build_opener(_NoRedirectHandler())


def _is_safe_https_url(url, allowed_hosts):
    if not isinstance(url, str):
        return False
    parts = urlsplit(url)
    return (
        parts.scheme == "https"
        and parts.hostname in allowed_hosts
        and not parts.username
        and not parts.password
        and parts.port in (None, 443)
    )


def graph_version():
    value = os.getenv("CLIPFORGE_FACEBOOK_GRAPH_VERSION", "v27.0")
    if not re.fullmatch(r"v\d+\.\d+", value):
        raise ValueError("La versión configurada de Graph API no es válida.")
    return value


def client_id(provider):
    if provider == "youtube":
        return os.getenv("CLIPFORGE_YOUTUBE_CLIENT_ID", "").strip()
    if provider == "facebook":
        return os.getenv("CLIPFORGE_FACEBOOK_APP_ID", "").strip()
    return ""


def client_secret(provider):
    if provider == "youtube":
        return os.getenv("CLIPFORGE_YOUTUBE_CLIENT_SECRET", "")
    if provider == "facebook":
        return os.getenv("CLIPFORGE_FACEBOOK_APP_SECRET", "")
    return ""


def missing_env(provider):
    """Return missing environment variable NAMES (never values) for a provider."""
    names = PROVIDER_ENV.get(provider)
    if not names:
        return []
    return [name for name in names if not os.getenv(name, "").strip()]


def configured(provider):
    return provider in PROVIDER_ENV and not missing_env(provider)


def authorization_url(provider, state, challenge, redirect_uri):
    if not configured(provider):
        raise ValueError("Falta la configuración OAuth del proveedor.")
    if provider == "youtube":
        endpoint, params = YT_AUTH, {
            "client_id": client_id(provider),
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": YT_SCOPES,
            "access_type": "offline",
            "include_granted_scopes": "true",
            "prompt": "consent",
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
    elif provider == "facebook":
        endpoint, params = FB_AUTH.format(version=graph_version()), {
            "client_id": client_id(provider),
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": FB_SCOPES,
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
    else:
        raise ValueError("Proveedor no disponible.")
    return endpoint + "?" + urlencode(params)


def _validate_youtube_metadata(metadata):
    title = metadata.get("title", "")
    description = metadata.get("description", "")
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= YT_MAX_TITLE_CHARS:
        raise ValueError(f"El título de YouTube debe tener entre 1 y {YT_MAX_TITLE_CHARS} caracteres.")
    if "\r" in title or "\n" in title:
        raise ValueError("El título debe ocupar una sola línea.")
    if not isinstance(description, str) or len(description.encode("utf-8")) > YT_MAX_DESCRIPTION_BYTES:
        raise ValueError(f"La descripción de YouTube no puede superar los {YT_MAX_DESCRIPTION_BYTES} bytes.")
    if "<" in title or ">" in title or "<" in description or ">" in description:
        raise ValueError("En YouTube el título y la descripción no pueden contener < ni >.")


def _json_request(url, method="GET", fields=None, headers=None):
    data = urlencode(fields).encode("utf-8") if fields is not None else None
    request = Request(
        url,
        data=data,
        headers={
            "Accept": "application/json",
            **({"Content-Type": "application/x-www-form-urlencoded"} if data is not None else {}),
            **(headers or {}),
        },
        method=method,
    )
    try:
        with _OPENER.open(request, timeout=30) as response:
            raw = response.read(2 * 1024 * 1024)
    except (HTTPError, URLError, OSError, TimeoutError) as exc:
        if isinstance(exc, TimeoutError):
            raise
        raise RuntimeError("El proveedor no pudo completar la solicitud.") from None
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise RuntimeError("El proveedor devolvió una respuesta no válida.") from None
    if not isinstance(value, dict) or "error" in value:
        raise RuntimeError("El proveedor rechazó la solicitud o los permisos.")
    return value


def exchange(provider, code, verifier, redirect_uri):
    if not configured(provider):
        raise ValueError("Falta la configuración OAuth del proveedor.")
    fields = {
        "code": code,
        "client_id": client_id(provider),
        "client_secret": client_secret(provider),
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
        "code_verifier": verifier,
    }
    if provider == "youtube":
        tokens = _json_request(YT_TOKEN, method="POST", fields=fields)
        access = tokens.get("access_token")
        if not isinstance(access, str) or len(access) < 8:
            raise RuntimeError("YouTube no devolvió un token válido.")
        refresh = tokens.get("refresh_token")
        expires = time.time() + max(0, int(tokens.get("expires_in", 3600)))
        channels, page_token = [], None
        for _ in range(MAX_PAGES):
            query = {"part": "id,snippet", "mine": "true", "maxResults": 50}
            if page_token:
                query["pageToken"] = page_token
            result = _json_request(
                YT_API + "/channels?" + urlencode(query),
                headers={"Authorization": "Bearer " + access},
            )
            for item in result.get("items", []):
                channel_id = item.get("id")
                name = (item.get("snippet") or {}).get("title")
                if isinstance(channel_id, str) and isinstance(name, str):
                    channels.append({
                        "id": channel_id,
                        "name": name,
                        "token": {"access_token": access, "refresh_token": refresh, "expires_at": expires},
                    })
            page_token = result.get("nextPageToken")
            if not page_token:
                break
        return channels
    if provider == "facebook":
        token_url = FB_GRAPH.format(version=graph_version()) + "/oauth/access_token"
        tokens = _json_request(token_url, method="POST", fields=fields)
        user_token = tokens.get("access_token")
        if not isinstance(user_token, str) or len(user_token) < 8:
            raise RuntimeError("Facebook no devolvió un token válido.")
        long_lived = _json_request(
            token_url,
            method="POST",
            fields={
                "grant_type": "fb_exchange_token",
                "client_id": client_id(provider),
                "client_secret": client_secret(provider),
                "fb_exchange_token": user_token,
            },
        )
        user_token = long_lived.get("access_token") or user_token
        next_url = FB_GRAPH.format(version=graph_version()) + "/me/accounts?" + urlencode({
            "fields": "id,name,access_token,tasks",
            "limit": 100,
        })
        pages = []
        for _ in range(MAX_PAGES):
            if not _is_safe_https_url(next_url, (ALLOWED_FB_GRAPH_HOST,)):
                break
            result = _json_request(next_url, headers={"Authorization": "Bearer " + user_token})
            for page in result.get("data", []):
                tasks, page_token = page.get("tasks") or [], page.get("access_token")
                if (
                    "CREATE_CONTENT" in tasks
                    and isinstance(page.get("id"), str)
                    and isinstance(page.get("name"), str)
                    and isinstance(page_token, str)
                ):
                    pages.append({
                        "id": page["id"],
                        "name": page["name"],
                        "token": {"access_token": page_token},
                    })
            paging = result.get("paging")
            candidate = paging.get("next") if isinstance(paging, dict) else None
            if not candidate or not _is_safe_https_url(candidate, (ALLOWED_FB_GRAPH_HOST,)):
                break
            next_url = candidate
        return pages
    raise ValueError("Proveedor no disponible.")


def _youtube_access(token):
    access = token.get("access_token")
    expires = token.get("expires_at", 0)
    if isinstance(access, str) and isinstance(expires, (int, float)) and expires > time.time() + 60:
        return access
    refresh = token.get("refresh_token")
    if not isinstance(refresh, str) or not refresh:
        raise ValueError("Vuelve a vincular el canal de YouTube.")
    result = _json_request(
        YT_TOKEN,
        method="POST",
        fields={
            "client_id": client_id("youtube"),
            "client_secret": client_secret("youtube"),
            "refresh_token": refresh,
            "grant_type": "refresh_token",
        },
    )
    access = result.get("access_token")
    if not isinstance(access, str) or len(access) < 8:
        raise RuntimeError("YouTube no renovó la autorización.")
    token["access_token"] = access
    if isinstance(result.get("refresh_token"), str) and result["refresh_token"]:
        token["refresh_token"] = result["refresh_token"]
    token["expires_at"] = time.time() + max(0, int(result.get("expires_in", 3600)))
    return access


def _stream_upload(url, headers, path, prefix=b"", suffix=b""):
    if not _is_safe_https_url(url, ALLOWED_UPLOAD_HOSTS):
        raise RuntimeError("El proveedor devolvió una dirección de carga no válida.")
    parts = urlsplit(url)
    request_path = parts.path + (("?" + parts.query) if parts.query else "")
    method = "PUT" if parts.hostname in ("www.googleapis.com", "youtube.googleapis.com") and "/upload/" in parts.path else "POST"
    conn = HTTPSConnection(parts.hostname, 443, timeout=90, context=ssl.create_default_context())
    try:
        conn.putrequest(method, request_path)
        for name, value in headers.items():
            conn.putheader(name, value)
        conn.endheaders()
        if prefix:
            conn.send(prefix)
        with path.open("rb") as source:
            while chunk := source.read(1024 * 1024):
                conn.send(chunk)
        if suffix:
            conn.send(suffix)
        response = conn.getresponse()
        raw = response.read(2 * 1024 * 1024)
        if response.status >= 500:
            raise TimeoutError("El proveedor puede haber recibido el video.")
        if response.status < 200 or response.status >= 300:
            raise RuntimeError("El proveedor rechazó el video o sus metadatos.")
        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise RuntimeError("El proveedor devolvió una respuesta no válida.") from None
        if not isinstance(value, dict) or "error" in value:
            raise RuntimeError("El proveedor no confirmó el video.")
        return value
    except (TimeoutError, RuntimeError):
        raise
    except OSError:
        raise TimeoutError("La conexión terminó sin confirmar el resultado.") from None
    finally:
        conn.close()


def _youtube_upload(token, path, metadata):
    _validate_youtube_metadata(metadata)
    access = _youtube_access(token)
    body = json.dumps(
        {
            "snippet": {"title": metadata["title"], "description": metadata["description"]},
            "status": {"privacyStatus": metadata["privacy"]},
        },
        ensure_ascii=False,
    ).encode("utf-8")
    request = Request(
        YT_UPLOAD + "?" + urlencode({"uploadType": "resumable", "part": "snippet,status"}),
        data=body,
        method="POST",
        headers={
            "Authorization": "Bearer " + access,
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Type": "video/mp4",
            "X-Upload-Content-Length": str(path.stat().st_size),
        },
    )
    try:
        with _OPENER.open(request, timeout=30) as response:
            location = response.headers.get("Location")
    except (HTTPError, URLError, OSError, TimeoutError):
        raise RuntimeError("YouTube no inició la carga del video.") from None
    if not _is_safe_https_url(location, ("www.googleapis.com", "youtube.googleapis.com")):
        raise RuntimeError("YouTube devolvió una dirección de carga no válida.")
    result = _stream_upload(
        location,
        {
            "Authorization": "Bearer " + access,
            "Content-Type": "video/mp4",
            "Content-Length": str(path.stat().st_size),
        },
        path,
    )
    remote = result.get("id")
    if not isinstance(remote, str) or not remote:
        raise RuntimeError("YouTube no confirmó el video.")
    return remote


def _facebook_upload(account_id, token, path, metadata):
    access = token.get("access_token")
    if not isinstance(access, str) or len(access) < 8 or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", account_id):
        raise ValueError("Vuelve a vincular la Página de Facebook.")
    file_size = path.stat().st_size
    if file_size > FB_DIRECT_MAX_BYTES:
        raise ValueError("Facebook directo admite hasta 1 GB; para archivos mayores se requiere carga reanudable.")
    boundary = "ClipForge" + os.urandom(18).hex()

    def form(name, value):
        if not re.fullmatch(r"[a-z_]+", name):
            raise ValueError("Campo de metadatos no válido.")
        encoded = str(value).encode("utf-8")
        return (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n".encode("ascii")
            + encoded
            + b"\r\n"
        )

    prefix = form("title", metadata["title"]) + form("description", metadata["description"])
    prefix += (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"source\"; filename=\"clip.mp4\"\r\n"
        "Content-Type: video/mp4\r\n\r\n"
    ).encode("ascii")
    suffix = f"\r\n--{boundary}--\r\n".encode("ascii")
    upload_url = FB_VIDEO.format(version=graph_version()) + f"/{account_id}/videos"
    size = len(prefix) + file_size + len(suffix)
    # Stream the file directly so large exports never sit in memory.
    result = _stream_upload(
        upload_url,
        {
            "Authorization": "Bearer " + access,
            "Content-Type": "multipart/form-data; boundary=" + boundary,
            "Content-Length": str(size),
        },
        path,
        prefix,
        suffix,
    )
    remote = result.get("id")
    if not isinstance(remote, str) or not remote:
        raise RuntimeError("Facebook no confirmó el video.")
    return remote


def upload(dest, token, path, metadata):
    match = re.fullmatch(r"(youtube|facebook):([A-Za-z0-9_-]{1,128})", dest)
    if not match:
        raise ValueError("El destino no es válido.")
    provider, account_id = match.groups()
    if provider == "youtube":
        return _youtube_upload(token, path, metadata)
    return _facebook_upload(account_id, token, path, metadata)
