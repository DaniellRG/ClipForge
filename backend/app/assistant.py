"""Provider layer of the AI assistant.

Claude goes through the official ``anthropic`` SDK. GPT, Gemini, OpenRouter, Ollama and
LM Studio share the Chat Completions shape and are called with urllib. Keys come in as
arguments, are only placed in the request headers, and are scrubbed from every error.
"""
import base64
import ipaddress
import json
import urllib.error
import urllib.parse
import urllib.request

_urlopen = urllib.request.urlopen
TIMEOUT = 120
MAX_TOKENS = 8000
ROLES = ("user", "assistant")
MAX_FRAMES = 3

_PROVIDERS = {
    "claude": {"label": "Claude", "base": "https://api.anthropic.com", "local": False, "model": "claude-opus-5-6"},
    "openai": {"label": "GPT (OpenAI)", "base": "https://api.openai.com/v1", "local": False, "model": ""},
    "gemini": {"label": "Gemini", "base": "https://generativelanguage.googleapis.com/v1beta/openai", "local": False, "model": ""},
    "openrouter": {"label": "OpenRouter", "base": "https://openrouter.ai/api/v1", "local": False, "model": ""},
    "ollama": {"label": "Ollama", "base": "http://localhost:11434/v1", "local": True, "model": ""},
    "lmstudio": {"label": "LM Studio", "base": "http://localhost:1234/v1", "local": True, "model": ""},
}

# Anthropic list prices in USD per million tokens (input, output).
CLAUDE_PRICES = {
    "claude-fable-5-2": (8.0, 40.0),
    "claude-opus-5-6": (4.0, 20.0),
    "claude-opus-5-5": (4.0, 20.0),
    "claude-sonnet-5-6": (2.0, 10.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-haiku-5-5": (0.10, 0.50),
}
# Models that accept the server-side refusal fallback (Haiku has none).
_FALLBACK_MODELS = {"claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-6", "claude-opus-5-5",
                    "claude-opus-5", "claude-sonnet-5-6", "claude-sonnet-5-5"}
_FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AssistantError(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def catalog():
    return [{"id": pid, "label": p["label"], "local": p["local"], "base_url": p["base"], "model": p["model"]}
            for pid, p in _PROVIDERS.items()]


def _provider(pid):
    p = _PROVIDERS.get(pid)
    if not p:
        raise AssistantError("Proveedor desconocido.")
    return p


def base_url(pid, custom=None):
    """Cloud providers always use their official host; local ones accept a custom URL."""
    p = _provider(pid)
    if not p["local"] or not custom:
        return p["base"]
    u = urllib.parse.urlparse(custom.strip())
    if u.scheme not in ("http", "https") or not u.hostname:
        raise AssistantError("La dirección del servidor local tiene que empezar con http:// o https://.")
    return custom.strip().rstrip("/")


def is_private(pid, custom=None):
    """True when nothing leaves this computer: a local provider on a loopback address."""
    p = _provider(pid)
    if not p["local"]:
        return False
    host = urllib.parse.urlparse(base_url(pid, custom)).hostname or ""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _check(pid, model, messages, key):
    p = _provider(pid)
    if not model or not isinstance(model, str):
        raise AssistantError("Elegí un modelo en la configuración del asistente.")
    if not messages or not isinstance(messages, list):
        raise AssistantError("No hay nada para preguntar.")
    for m in messages:
        if not isinstance(m, dict) or m.get("role") not in ROLES or not isinstance(m.get("content"), str):
            raise AssistantError("El mensaje no es válido.")
    if messages[-1]["role"] != "user":
        raise AssistantError("El último mensaje tiene que ser tuyo.")
    if not p["local"] and not key:
        raise AssistantError(f"Falta la clave de {p['label']}: cargala en la configuración del asistente.")
    return p


def _scrub(text, key):
    text = str(text or "")
    return text.replace(key, "***") if key else text


def _status_message(status, label):
    if status == 401:
        return f"La clave no es válida o fue revocada. Revisala en la configuración de {label}."
    if status == 402:
        return f"La cuenta de {label} no tiene saldo. Cargá crédito y volvé a probar."
    if status == 403:
        return f"La clave no tiene permiso para usar ese modelo de {label}."
    if status == 404:
        return f"Ese modelo no existe en {label} o tu cuenta no tiene acceso."
    if status == 429:
        return f"Llegaste al límite de pedidos de {label}. Esperá un momento y volvé a probar."
    if status in (500, 502, 503, 504, 529):
        return f"{label} está saturado o caído. Probá de nuevo en un rato."
    return f"{label} respondió con un error ({status})."


def _offline_message(p):
    if p["local"]:
        return f"No encontré {p['label']} en esta PC. ¿Está abierto y con un modelo cargado?"
    return f"No pude conectarme con {p['label']}. Revisá tu conexión a internet."


REFUSAL = "El modelo prefirió no responder a ese pedido. Probá pedirlo de otra forma."


def _b64(frame):
    return base64.b64encode(frame).decode("ascii")


# --- Chat Completions ---------------------------------------------------------------

def _request(pid, path, key, custom, body=None):
    p = _provider(pid)
    url = base_url(pid, custom) + path
    headers = {"Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if key and not p["local"]:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
    try:
        with _urlopen(req, timeout=TIMEOUT) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise AssistantError(_status_message(e.code, p["label"]), status=e.code) from None
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
        raise AssistantError(_offline_message(p)) from None
    except ValueError:
        raise AssistantError(f"{p['label']} respondió algo que no entiendo.") from None


def _openai_chat(pid, p, model, messages, system, frames, key, custom):
    out = [{"role": "system", "content": system}] if system else []
    for i, m in enumerate(messages):
        if i == len(messages) - 1 and frames:
            parts = [{"type": "text", "text": m["content"]}]
            parts += [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + _b64(f)}}
                      for f in frames]
            out.append({"role": m["role"], "content": parts})
        else:
            out.append({"role": m["role"], "content": m["content"]})
    data = _request(pid, "/chat/completions", key, custom, {"model": model, "messages": out})
    try:
        choice = data["choices"][0]
        text = choice["message"].get("content") or ""
    except (KeyError, IndexError, TypeError, AttributeError):
        raise AssistantError(f"{p['label']} respondió algo que no entiendo.") from None
    if choice.get("finish_reason") == "content_filter" and not text:
        raise AssistantError(REFUSAL)
    usage = data.get("usage") or {}
    return {
        "reply": text,
        "usage": {"input": int(usage.get("prompt_tokens") or 0), "output": int(usage.get("completion_tokens") or 0)},
        "cost": 0 if p["local"] else None,
        "free": p["local"],
        "model": data.get("model") or model,
    }


# --- Claude ------------------------------------------------------------------------

def _claude_client(key):
    import anthropic
    return anthropic.Anthropic(api_key=key, max_retries=1, timeout=TIMEOUT)


def _claude_error(e, p, key):
    import anthropic
    if isinstance(e, anthropic.APIConnectionError):
        return AssistantError(_offline_message(p))
    status = getattr(e, "status_code", None)
    if status:
        return AssistantError(_status_message(status, p["label"]), status=status)
    return AssistantError(_scrub(f"{p['label']} falló: {e}", key))


def claude_cost(model, inp, out):
    price = CLAUDE_PRICES.get(model)
    if not price:
        return None
    return inp * price[0] / 1e6 + out * price[1] / 1e6


def _claude_chat(p, model, messages, system, frames, key):
    import anthropic
    msgs = []
    for i, m in enumerate(messages):
        if i == len(messages) - 1 and frames:
            blocks = [{"type": "text", "text": m["content"]}]
            blocks += [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": _b64(f)}}
                       for f in frames]
            msgs.append({"role": m["role"], "content": blocks})
        else:
            msgs.append({"role": m["role"], "content": m["content"]})
    kw = {"model": model, "max_tokens": MAX_TOKENS, "messages": msgs, "output_config": {"effort": "medium"}}
    if system:
        kw["system"] = system
    if model in _FALLBACK_MODELS:
        kw["betas"] = [_FALLBACK_BETA]
        kw["fallbacks"] = "default"
    try:
        resp = _claude_client(key).beta.messages.create(**kw)
    except anthropic.AnthropicError as e:
        raise _claude_error(e, p, key) from None
    text = "".join(getattr(b, "text", "") for b in resp.content if getattr(b, "type", "") == "text")
    if resp.stop_reason == "refusal" and not text:
        raise AssistantError(REFUSAL)
    inp, out = int(resp.usage.input_tokens or 0), int(resp.usage.output_tokens or 0)
    return {"reply": text, "usage": {"input": inp, "output": out},
            "cost": claude_cost(resp.model, inp, out), "free": False, "model": resp.model}


# --- Public API ----------------------------------------------------------------------

def chat(pid, model, messages, system=None, frames=None, key=None, base_url=None):
    """Send one conversation; return {reply, usage, cost, free, model}."""
    p = _check(pid, model, messages, key)
    frames = [f for f in (frames or []) if f][:MAX_FRAMES]
    if pid == "claude":
        return _claude_chat(p, model, messages, system, frames, key)
    return _openai_chat(pid, p, model, messages, system, frames, key, base_url)


def test_connection(pid, key=None, base_url=None):
    """Check the key/server with a cheap model listing; return {ok, models}."""
    p = _provider(pid)
    if not p["local"] and not key:
        raise AssistantError(f"Falta la clave de {p['label']}: cargala en la configuración del asistente.")
    if pid == "claude":
        import anthropic
        try:
            page = _claude_client(key).models.list(limit=100)
        except anthropic.AnthropicError as e:
            raise _claude_error(e, p, key) from None
        return {"ok": True, "models": sorted(m.id for m in page.data)}
    data = _request(pid, "/models", key, base_url)
    items = data.get("data") if isinstance(data, dict) else None
    models = sorted({str(m.get("id")) for m in items or [] if isinstance(m, dict) and m.get("id")})
    return {"ok": True, "models": models}


test_connection.__test__ = False  # not a pytest test despite the name
