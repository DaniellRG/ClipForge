"""Provider layer of the AI assistant.

Claude goes through the official ``anthropic`` SDK. GPT, Gemini, OpenRouter, Ollama and
LM Studio share the Chat Completions shape and are called with urllib. Keys come in as
arguments, are only placed in the request headers, and are scrubbed from every error.
"""
import base64
import ipaddress
import json
import re
import uuid
import urllib.error
import urllib.parse
import urllib.request

_urlopen = urllib.request.urlopen
TIMEOUT = 120
MAX_TOKENS = 8000
ROLES = ("user", "assistant")
MAX_FRAMES = 3
# Tool calling (stage C): neutral messages also carry assistant tool_calls and tool results.
TOOL_NAME = re.compile(r"[a-z][a-z0-9_]{1,40}")
MAX_TOOLS, MAX_TOOL_DESC, MAX_TOOL_SCHEMA = 48, 1000, 8000
MAX_MESSAGES, MAX_CONTENT, MAX_TOOL_CALLS, MAX_RAW = 120, 20000, 20, 200000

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


def _size(obj):
    return len(json.dumps(obj, ensure_ascii=False))


def _clean_call(c):
    if not isinstance(c, dict) or not isinstance(c.get("id"), str) or not c["id"] or len(c["id"]) > 100:
        raise AssistantError("Un pedido de herramienta no es válido.")
    if not isinstance(c.get("name"), str) or not TOOL_NAME.fullmatch(c["name"]):
        raise AssistantError("Un pedido de herramienta no es válido.")
    args = c.get("args", {})
    if not isinstance(args, dict) or _size(args) > MAX_CONTENT:
        raise AssistantError("Un pedido de herramienta no es válido.")
    return {"id": c["id"], "name": c["name"], "args": args}


def clean_messages(messages):
    """Validate a neutral conversation and keep only the known fields."""
    if not messages or not isinstance(messages, list) or len(messages) > MAX_MESSAGES:
        raise AssistantError("La conversación no es válida.")
    out = []
    for m in messages:
        role = m.get("role") if isinstance(m, dict) else None
        content = m.get("content") if isinstance(m, dict) else None
        if role not in ("user", "assistant", "tool") or not isinstance(content, str) or len(content) > MAX_CONTENT:
            raise AssistantError("Un mensaje de la conversación no es válido.")
        if role == "user":
            if not content.strip():
                raise AssistantError("Un mensaje de la conversación no es válido.")
            out.append({"role": "user", "content": content})
        elif role == "assistant":
            calls = m.get("tool_calls") or []
            if not isinstance(calls, list) or len(calls) > MAX_TOOL_CALLS:
                raise AssistantError("Un pedido de herramienta no es válido.")
            msg = {"role": "assistant", "content": content, "tool_calls": [_clean_call(c) for c in calls]}
            if not content.strip() and not msg["tool_calls"]:
                raise AssistantError("Un mensaje de la conversación no es válido.")
            raw = m.get("raw")
            if raw is not None:
                if not isinstance(raw, list) or not all(isinstance(b, dict) for b in raw) or _size(raw) > MAX_RAW:
                    raise AssistantError("Un mensaje de la conversación no es válido.")
                msg["raw"] = raw
            out.append(msg)
        else:
            tid, name = m.get("tool_call_id"), m.get("name")
            if not isinstance(tid, str) or not tid or not isinstance(name, str) or not TOOL_NAME.fullmatch(name):
                raise AssistantError("Un resultado de herramienta no es válido.")
            out.append({"role": "tool", "tool_call_id": tid, "name": name, "content": content})
    if out[-1]["role"] not in ("user", "tool"):
        raise AssistantError("El último mensaje tiene que ser tuyo.")
    return out


def clean_tools(tools):
    """Validate the tool catalog the panel offers; None or [] means plain chat."""
    if tools is None:
        return []
    if not isinstance(tools, list) or len(tools) > MAX_TOOLS:
        raise AssistantError("La lista de herramientas no es válida.")
    out, seen = [], set()
    for t in tools:
        if not isinstance(t, dict) or not isinstance(t.get("name"), str) or not TOOL_NAME.fullmatch(t["name"]) or t["name"] in seen:
            raise AssistantError("La lista de herramientas no es válida.")
        desc, params = t.get("description", ""), t.get("parameters")
        if not isinstance(desc, str) or len(desc) > MAX_TOOL_DESC:
            raise AssistantError("La lista de herramientas no es válida.")
        if not isinstance(params, dict) or params.get("type") != "object" or _size(params) > MAX_TOOL_SCHEMA:
            raise AssistantError("La lista de herramientas no es válida.")
        seen.add(t["name"])
        out.append({"name": t["name"], "description": desc, "parameters": params})
    return out


def _last_user(messages):
    return max(i for i, m in enumerate(messages) if m["role"] == "user") if any(m["role"] == "user" for m in messages) else -1


def _check(pid, model, messages, key):
    p = _provider(pid)
    if not model or not isinstance(model, str):
        raise AssistantError("Elegí un modelo en la configuración del asistente.")
    if not messages or not isinstance(messages, list):
        raise AssistantError("No hay nada para preguntar.")
    messages[:] = clean_messages(messages)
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
        msg = _status_message(e.code, p["label"])
        if e.code in (400, 422):
            reason = _error_reason(e)
            if reason:
                msg = _scrub(f"{msg[:-1]}: {reason}", key)
        raise AssistantError(msg, status=e.code) from None
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
        raise AssistantError(_offline_message(p)) from None
    except ValueError:
        raise AssistantError(f"{p['label']} respondió algo que no entiendo.") from None


def _error_reason(e):
    """The provider's own short explanation of a rejected request, when it sends one."""
    try:
        data = json.loads(e.read(20000).decode("utf-8", "replace"))
    except (ValueError, OSError, AttributeError):
        return ""
    if isinstance(data, list) and data:
        data = data[0]
    err = data.get("error") if isinstance(data, dict) else None
    msg = err.get("message") if isinstance(err, dict) else err if isinstance(err, str) else None
    return " ".join(str(msg).split())[:240] if msg else ""


_THOUGHT_TAG = re.compile(r"</?(?:think|thought|thinking)>", re.I)


def strip_thoughts(text):
    """Drop the reasoning some models write into the reply (<thought>…</thought>, <think>…</think>)."""
    if not text or not _THOUGHT_TAG.search(text):
        return text
    text = re.sub(r"<(think|thought|thinking)>.*?</\1>", "", text, flags=re.S | re.I)
    parts = _THOUGHT_TAG.split(text)
    if len(parts) > 1:   # unbalanced tags: the answer is what comes after the last one
        text = parts[-1] if len(parts) > 2 or not parts[0].strip() else parts[0]
    return text.strip()


def _openai_messages(messages, system, frames):
    out = [{"role": "system", "content": system}] if system else []
    last_user = _last_user(messages)
    for i, m in enumerate(messages):
        if m["role"] == "tool":
            out.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]})
        elif m["role"] == "assistant" and m.get("tool_calls"):
            out.append({"role": "assistant", "content": m["content"] or None, "tool_calls": [
                {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": json.dumps(c["args"])}}
                for c in m["tool_calls"]]})
        elif i == last_user and frames:
            parts = [{"type": "text", "text": m["content"]}]
            parts += [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + _b64(f)}}
                      for f in frames]
            out.append({"role": m["role"], "content": parts})
        else:
            out.append({"role": m["role"], "content": m["content"]})
    return out


def _openai_calls(message):
    calls = []
    for c in message.get("tool_calls") or []:
        fn = c.get("function") if isinstance(c, dict) else None
        if not isinstance(fn, dict) or not isinstance(fn.get("name"), str):
            continue
        raw = fn.get("arguments")
        call = {"id": str(c.get("id") or "call_" + uuid.uuid4().hex[:12]), "name": fn["name"]}
        try:
            args = raw if isinstance(raw, dict) else json.loads(raw or "{}")
        except ValueError:
            args = None
        if isinstance(args, dict):
            call["args"] = args
        else:
            call.update(args={}, bad_args=True)
        calls.append(call)
    return calls


def _openai_chat(pid, p, model, messages, system, frames, key, custom, tools=None):
    body = {"model": model, "messages": _openai_messages(messages, system, frames)}
    unsupported = False
    if tools:
        body["tools"] = [{"type": "function", "function": t} for t in tools]
        try:
            data = _request(pid, "/chat/completions", key, custom, body)
        except AssistantError as e:
            if e.status != 400:
                raise
            # Many local models reject tools: keep chatting without them.
            body.pop("tools")
            data = _request(pid, "/chat/completions", key, custom, body)
            unsupported = True
    else:
        data = _request(pid, "/chat/completions", key, custom, body)
    try:
        choice = data["choices"][0]
        text = strip_thoughts(choice["message"].get("content") or "")
        calls = _openai_calls(choice["message"])
    except (KeyError, IndexError, TypeError, AttributeError):
        raise AssistantError(f"{p['label']} respondió algo que no entiendo.") from None
    if choice.get("finish_reason") == "content_filter" and not text and not calls:
        raise AssistantError(REFUSAL)
    usage = data.get("usage") or {}
    out = {
        "reply": text,
        "tool_calls": calls,
        "usage": {"input": int(usage.get("prompt_tokens") or 0), "output": int(usage.get("completion_tokens") or 0)},
        "cost": 0 if p["local"] else None,
        "free": p["local"],
        "model": data.get("model") or model,
    }
    if unsupported:
        out["tools_unsupported"] = True
    return out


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
        msg = _status_message(status, p["label"])
        body = getattr(e, "body", None)
        err = body.get("error") if isinstance(body, dict) else None
        reason = " ".join(str(err.get("message") or "").split())[:240] if isinstance(err, dict) else ""
        if status == 400 and "credit balance" in reason.lower():
            msg = ("Tu cuenta de la API de Claude no tiene crédito. Cargalo en platform.claude.com → Billing; "
                   "la API se paga aparte de Claude Pro o Max.")
        elif status in (400, 422) and reason:
            msg = _scrub(f"{msg[:-1]}: {reason}", key)
        return AssistantError(msg, status=status)
    return AssistantError(_scrub(f"{p['label']} falló: {e}", key))


def claude_cost(model, inp, out):
    price = CLAUDE_PRICES.get(model)
    if not price:
        return None
    return inp * price[0] / 1e6 + out * price[1] / 1e6


def _claude_messages(messages, frames):
    msgs = []
    last_user = _last_user(messages)
    for i, m in enumerate(messages):
        if m["role"] == "tool":
            block = {"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m["content"]}
            if msgs and msgs[-1]["role"] == "user" and isinstance(msgs[-1]["content"], list) \
                    and all(b.get("type") == "tool_result" for b in msgs[-1]["content"]):
                msgs[-1]["content"].append(block)
            else:
                msgs.append({"role": "user", "content": [block]})
        elif m["role"] == "assistant" and m.get("raw"):
            # Replay Claude's own blocks unchanged (thinking signatures included).
            msgs.append({"role": "assistant", "content": m["raw"]})
        elif m["role"] == "assistant" and m.get("tool_calls"):
            blocks = [{"type": "text", "text": m["content"]}] if m["content"].strip() else []
            blocks += [{"type": "tool_use", "id": c["id"], "name": c["name"], "input": c["args"]} for c in m["tool_calls"]]
            msgs.append({"role": "assistant", "content": blocks})
        elif i == last_user and frames:
            blocks = [{"type": "text", "text": m["content"]}]
            blocks += [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": _b64(f)}}
                       for f in frames]
            msgs.append({"role": m["role"], "content": blocks})
        else:
            msgs.append({"role": m["role"], "content": m["content"]})
    return msgs


def _dump(block):
    if hasattr(block, "model_dump"):
        return block.model_dump(exclude_none=True)
    return dict(vars(block))


def _claude_chat(p, model, messages, system, frames, key, tools=None):
    import anthropic
    kw = {"model": model, "max_tokens": MAX_TOKENS, "messages": _claude_messages(messages, frames),
          "output_config": {"effort": "medium"}}
    if system:
        kw["system"] = system
    if tools:
        kw["tools"] = [{"name": t["name"], "description": t["description"], "input_schema": t["parameters"]} for t in tools]
    if model in _FALLBACK_MODELS:
        kw["betas"] = [_FALLBACK_BETA]
        kw["fallbacks"] = "default"
    try:
        resp = _claude_client(key).beta.messages.create(**kw)
    except anthropic.AnthropicError as e:
        raise _claude_error(e, p, key) from None
    text = "".join(getattr(b, "text", "") for b in resp.content if getattr(b, "type", "") == "text")
    calls = [{"id": b.id, "name": b.name, "args": b.input if isinstance(b.input, dict) else {}}
             for b in resp.content if getattr(b, "type", "") == "tool_use"]
    if resp.stop_reason == "refusal" and not text and not calls:
        raise AssistantError(REFUSAL)
    inp, out = int(resp.usage.input_tokens or 0), int(resp.usage.output_tokens or 0)
    return {"reply": text, "tool_calls": calls, "raw": [_dump(b) for b in resp.content], "usage": {"input": inp, "output": out},
            "cost": claude_cost(resp.model, inp, out), "free": False, "model": resp.model}


# --- Public API ----------------------------------------------------------------------

def chat(pid, model, messages, system=None, frames=None, key=None, base_url=None, tools=None):
    """Send one conversation; return {reply, tool_calls, usage, cost, free, model} (+ raw for Claude)."""
    messages = list(messages or [])
    p = _check(pid, model, messages, key)
    tools = clean_tools(tools)
    frames = [f for f in (frames or []) if f][:MAX_FRAMES]
    if pid == "claude":
        return _claude_chat(p, model, messages, system, frames, key, tools)
    return _openai_chat(pid, p, model, messages, system, frames, key, base_url, tools)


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
        return _model_list(pid, [{"id": m.id, "max_input_tokens": getattr(m, "max_input_tokens", None)} for m in page.data])
    data = _request(pid, "/models", key, base_url)
    items = [m for m in (data.get("data") if isinstance(data, dict) else None) or [] if isinstance(m, dict) and m.get("id")]
    return _model_list(pid, items)


# Model ids that are not for chatting (embeddings, images, video, speech, moderation).
_NOT_CHAT = re.compile(r"embed|whisper|tts|dall-e|imagen|veo|moderation|transcri|realtime|aqa|native-audio|"
                       r"-audio|lyria|[-/]image|computer-use|robotics", re.I)


def _is_free(pid, item):
    mid = str(item["id"])
    if _provider(pid)["local"]:
        return True
    if pid == "openrouter":
        price = item.get("pricing") if isinstance(item.get("pricing"), dict) else {}
        try:
            zero = float(price.get("prompt", 1)) == 0 and float(price.get("completion", 1)) == 0
        except (TypeError, ValueError):
            zero = False
        return mid.endswith(":free") or zero
    if pid == "gemini":   # the free tier of the Gemini API covers Flash and Gemma models, with limits
        return "flash" in mid or "gemma" in mid
    return False


def _version(mid):
    n = re.search(r"(\d+(?:\.\d+)?)", mid.split("/")[-1])
    return float(n.group(1)) if n else 0.0


def _model_list(pid, items):
    """{ok, models, free, suggested}: chat models only, the free ones, and a good first pick."""
    chat = {str(m["id"]): m for m in items if not _NOT_CHAT.search(str(m["id"]))}
    if pid == "gemini":
        chat = {k: v for k, v in chat.items() if "gemini" in k or "gemma" in k}
    models = sorted(chat)
    free = [m for m in models if _is_free(pid, chat[m])]
    pool = free or models
    plain = [m for m in pool if not re.search(r"[-_/.:](lite|preview|exp|nano|mini|tiny)(?![a-z])", m, re.I)] or pool
    suggested = max(plain, key=_version) if plain else ""
    out = {"ok": True, "models": models, "free": free, "suggested": suggested}
    context = {}
    for m in models:
        n = chat[m].get("context_length") or chat[m].get("max_input_tokens")
        if isinstance(n, int) and n > 0:
            context[m] = n
    if context:
        out["context"] = context
    return out


test_connection.__test__ = False  # not a pytest test despite the name
