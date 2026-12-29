"""What the assistant remembers (provider, model, cloud consent) and what it is told about the clips.

The config file holds no secrets: keys live in ``secret_store``.
"""
import json
import os

from . import assistant, config
from .ffmpeg_utils import check_ffmpeg_result, require_tool, run_capture

MAX_CLIPS = 12
CONTEXT_CHARS = 12000
FRAME_W = 512
MAX_MODEL = 200

SYSTEM = (
    "Sos el asistente de edición de ClipForge Studio, un editor de video para clips cortos "
    "(TikTok, Reels, Shorts) y streams. Ayudás con ideas, títulos, ganchos para los primeros "
    "segundos, qué partes cortar y qué clip conviene más publicar. Respondé en español, breve "
    "y concreto, con listas cuando sirvan. Cuando hables de un momento, citá el clip y el "
    "segundo. Si no tenés la transcripción de un clip, decilo en vez de inventar."
)


def config_path():
    return config.STORAGE / "assistant.json"


def defaults():
    return {"provider": "claude", "model": assistant.catalog()[0]["model"], "base_url": "", "cloud_ok": []}


def load():
    cfg = defaults()
    try:
        saved = json.loads(config_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return cfg
    if not isinstance(saved, dict):
        return cfg
    ids = {p["id"] for p in assistant.catalog()}
    if saved.get("provider") in ids:
        cfg["provider"] = saved["provider"]
        cfg["model"] = saved.get("model") if isinstance(saved.get("model"), str) else ""
        cfg["base_url"] = saved.get("base_url") if isinstance(saved.get("base_url"), str) else ""
    ok = saved.get("cloud_ok")
    if isinstance(ok, list):
        cfg["cloud_ok"] = [p for p in ok if p in ids]
    return cfg


def save(cfg):
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    clean = {k: cfg[k] for k in ("provider", "model", "base_url", "cloud_ok")}
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(clean, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def update(provider, model=None, base_url=None):
    """Validate and save the chosen provider; raises AssistantError on bad values."""
    p = next((c for c in assistant.catalog() if c["id"] == provider), None)
    if not p:
        raise assistant.AssistantError("Proveedor desconocido.")
    if model is None:
        model = p["model"]
    if not isinstance(model, str) or len(model) > MAX_MODEL:
        raise assistant.AssistantError("El nombre del modelo no es válido.")
    url = ""
    if p["local"] and base_url:
        if not isinstance(base_url, str):
            raise assistant.AssistantError("La dirección del servidor local no es válida.")
        url = assistant.base_url(provider, base_url)
    cfg = load()
    cfg.update(provider=provider, model=model.strip(), base_url=url)
    save(cfg)
    return cfg


def allow_cloud(provider):
    cfg = load()
    if provider not in {p["id"] for p in assistant.catalog()}:
        raise assistant.AssistantError("Proveedor desconocido.")
    if provider not in cfg["cloud_ok"]:
        cfg["cloud_ok"].append(provider)
        save(cfg)
    return cfg


def _clock(s):
    s = max(0, int(s))
    return f"{s // 60}:{s % 60:02d}"


def clip_context(clips, transcript_of):
    """Text describing each clip; ``transcript_of(asset, start, end)`` gives what was said."""
    lines, used = [], 0
    budget = CONTEXT_CHARS // max(1, min(len(clips), MAX_CLIPS))
    for c in clips[:MAX_CLIPS]:
        a, start, end = c["asset"], c["start"], c["end"]
        text = (transcript_of(a, start, end) or "").strip()
        if len(text) > budget:
            text = text[:budget].rsplit(" ", 1)[0] + "…"
        head = f"- {c['name']} (archivo «{a['name']}», del {_clock(start)} al {_clock(end)}, dura {round(end - start)} s)"
        lines.append(head + (f": «{text}»" if text else ": sin transcripción."))
        used += 1
    return "\n".join(lines), used


# Added when the panel offers editor tools: chat stays a chat, edits happen only on request.
AGENT = (
    "Podés editar el proyecto con las herramientas que tenés, pero solo cuando la persona te lo pide "
    "(\"cortalo\", \"ponele subtítulos\", \"editalo vos\"). Si solo pregunta o charla, respondé sin tocar nada. "
    "Si pide que hagas todo, hacelo completo; si pide algo puntual, hacé solo eso. Antes de editar llamá a "
    "get_project para conocer los ids y los tiempos de los clips; los tiempos de las herramientas son de la "
    "línea de tiempo. Si una herramienta falla, leé el error y probá otra cosa o explicalo. No repitas un "
    "cambio que ya hiciste. Al terminar, contá en pocas líneas qué cambiaste; la persona puede deshacerlo todo "
    "de una vez.\n\n"
    "Para mirar el video usá read_transcript (qué se dice y cuándo), find_scenes (cortes de cámara), "
    "find_strong_moments (gritos, risas, golpes) y find_best_clips (los mejores tramos de un medio); con add_clip "
    "armás clips nuevos con esos tramos.\n"
    "Recetas, si no te piden otra cosa:\n"
    "- Editar todo: quitar silencios y tomas repetidas, subtítulos, zoom en momentos fuertes y un título de gancho "
    "en los primeros segundos.\n"
    "- Gracioso: ritmo rápido (auto_pace o cortes cortos), subtítulos con estilo llamativo y emojis, zoom fuerte en "
    "las risas y los gritos, efectos de sonido (pop, whoosh) en los remates y textos cortos de reacción.\n"
    "- Serio: cortes limpios, sin efectos de sonido ni emojis, subtítulos sobrios, zoom suave o ninguno, voz limpia "
    "y fundidos suaves.\n"
    "- Crear clips mejores: find_best_clips en el medio, add_clip con los mejores tramos y después editarlos."
)


def system_prompt(context, agent=False):
    out = SYSTEM + ("\n\n" + AGENT if agent else "")
    if not context:
        return out
    return out + "\n\nClips del proyecto con lo que se dice en cada uno:\n" + context


def frames(path, start, end, count=3):
    """Up to ``count`` JPEG frames spread over the range, small enough to send."""
    out = []
    span = max(.1, end - start)
    for i in range(count):
        t = start + span * (i + .5) / count
        p = run_capture([require_tool("ffmpeg"), "-v", "error", "-ss", f"{t:.3f}", "-i", str(path), "-an",
                         "-frames:v", "1", "-vf", f"scale={FRAME_W}:-2", "-q:v", "5",
                         "-f", "image2pipe", "-vcodec", "mjpeg", "-"], text=False)
        check_ffmpeg_result(p, "leer los cuadros del clip")
        if p.stdout[:2] == b"\xff\xd8":
            out.append(p.stdout)
    return out
