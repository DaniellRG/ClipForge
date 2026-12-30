"""IA local: transcripción (faster-whisper), subtítulos, selección y puntuación de clips, armado de proyectos."""
import json, math, re, sys, threading, uuid
from .config import TEMP, WHISPER_MODEL
from .db import ex, one, q, replace_transcription
from .ffmpeg_utils import run_ffmpeg, silences

HOOK_WORDS = ["cómo", "como", "por qué", "por que", "secreto", "error", "nunca", "siempre", "mira", "mirá", "atención",
              "increíble", "truco", "clave", "gratis", "ojo", "cuidado", "problema", "tienes que", "tenés que",
              "how", "why", "secret", "mistake", "never", "always", "look", "stop", "wait", "best", "worst", "free"]
HOOK_PATTERN = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(word) for word in HOOK_WORDS) + r")(?!\w)", re.IGNORECASE)

# Estilos de subtítulos (los usa tanto el editor como la exportación en lote)
CAPTION_CATEGORIES = [("clasica", "Clásica"), ("palabra", "Palabra"), ("brillo", "Brillo"), ("resaltado", "Resaltado"),
                      ("monolinea", "Monolínea"), ("multilinea", "Multilínea"), ("enmarcado", "Enmarcado"), ("redes", "Redes")]


def _cp(label, cat, font, base, hl=None, key=None, out="#000000", ow=.08, shadow=.03, upper=False, box=False, glow=False, anim=False):
    return dict(label=label, cat=cat, font=font, base=base, hl=hl, key=key, out=out, ow=ow, shadow=shadow, upper=upper, box=box, glow=glow, anim=anim)


CAPTION_PRESETS = {
    # Clásica
    "clasico": _cp("Clásico", "clasica", "Arial", "#FFFFFF", key="#FFD84A", ow=.07),
    "sobrio": _cp("Sobrio", "clasica", "Segoe UI", "#FFFFFF", key="#FFD84A", ow=.05, shadow=.02),
    "cine": _cp("Cine", "clasica", "Georgia", "#F5F0E1", out="#000000", ow=.06, shadow=.04),
    "documental": _cp("Documental", "clasica", "Tahoma", "#FFFFFF", out="#1A1A1A", ow=.06, shadow=.05),
    "amarillo": _cp("Amarillo", "clasica", "Arial Black", "#FFE14A", out="#000000", ow=.08, shadow=.03),
    # Palabra (la palabra activa cambia de color)
    "karaoke": _cp("Karaoke", "palabra", "Arial Black", "#FFFFFF", hl="#FFE14A", ow=.10, upper=True, anim=True),
    "karaoke_cian": _cp("Karaoke cian", "palabra", "Arial Black", "#FFFFFF", hl="#2EE6FF", out="#001B33", ow=.10, upper=True, anim=True),
    "karaoke_verde": _cp("Karaoke verde", "palabra", "Bahnschrift", "#FFFFFF", hl="#5CFF7A", out="#052B12", ow=.10, anim=True),
    "palabra_rosa": _cp("Palabra rosa", "palabra", "Segoe UI Black", "#FFFFFF", hl="#FF4FA3", out="#2B0A1E", ow=.09, anim=True),
    "ritmo": _cp("Ritmo", "palabra", "Impact", "#FFFFFF", hl="#FF3B3B", key="#FFE14A", ow=.10, shadow=.04, upper=True, anim=True),
    "palabra_suave": _cp("Palabra suave", "palabra", "Segoe UI", "#E8E8E8", hl="#FFFFFF", out="#000000", ow=.05, shadow=.04),
    # Brillo
    "neon": _cp("Neón", "brillo", "Segoe UI Black", "#7DF9FF", hl="#FF3DCB", out="#25003D", ow=.08, shadow=0, glow=True, anim=True),
    "neon_verde": _cp("Neón verde", "brillo", "Segoe UI Black", "#B6FF6B", hl="#FFFFFF", out="#0B2B00", ow=.08, shadow=0, glow=True, anim=True),
    "neon_rosa": _cp("Neón rosa", "brillo", "Segoe UI Black", "#FF8AD8", hl="#FFFFFF", out="#3A0030", ow=.08, shadow=0, glow=True, anim=True),
    "aura": _cp("Aura dorada", "brillo", "Georgia", "#FFE9A8", hl="#FFB300", out="#3B2A00", ow=.07, shadow=0, glow=True),
    "laser": _cp("Láser", "brillo", "Bahnschrift", "#FFFFFF", hl="#FF2E2E", out="#3A0000", ow=.09, shadow=0, upper=True, glow=True, anim=True),
    # Resaltado (la caja toma el color de "out")
    "caja": _cp("Caja", "resaltado", "Bahnschrift", "#FFFFFF", hl="#4CFF9A", ow=.22, shadow=0, box=True),
    "caja_amarilla": _cp("Caja amarilla", "resaltado", "Segoe UI Black", "#111111", hl="#B00020", out="#FFD400", ow=.22, shadow=0, box=True),
    "caja_roja": _cp("Caja roja", "resaltado", "Segoe UI Black", "#FFFFFF", hl="#FFE14A", out="#D61F3C", ow=.22, shadow=0, box=True),
    "caja_verde": _cp("Caja verde", "resaltado", "Bahnschrift", "#0B2B12", hl="#FFFFFF", out="#5CFF7A", ow=.22, shadow=0, box=True),
    "caja_azul": _cp("Caja azul", "resaltado", "Segoe UI", "#FFFFFF", hl="#FFE14A", out="#1F4FD8", ow=.22, shadow=0, box=True),
    # Monolínea
    "minimal": _cp("Minimal", "monolinea", "Segoe UI", "#FFFFFF", out="#000000", ow=.03, shadow=.05),
    "fino": _cp("Fino", "monolinea", "Tahoma", "#F2F2F2", hl="#FFD84A", out="#101010", ow=.04, shadow=.03),
    # Multilínea
    "bloque": _cp("Bloque", "multilinea", "Arial Black", "#FFFFFF", hl="#FFE14A", ow=.12, shadow=.03, upper=True),
    "editorial": _cp("Editorial", "multilinea", "Georgia", "#FFFFFF", key="#FFD84A", out="#000000", ow=.06, shadow=.04),
    # Enmarcado
    "marco_blanco": _cp("Marco blanco", "enmarcado", "Segoe UI Black", "#111111", hl="#D61F3C", out="#FFFFFF", ow=.22, shadow=0, box=True),
    "marco_oscuro": _cp("Marco oscuro", "enmarcado", "Segoe UI", "#FFFFFF", hl="#7DF9FF", out="#000000", ow=.22, shadow=0, box=True),
    "marco_rosa": _cp("Marco rosa", "enmarcado", "Segoe UI Black", "#FFFFFF", hl="#FFF1A8", out="#E0338F", ow=.22, shadow=0, box=True),
    "marco_violeta": _cp("Marco violeta", "enmarcado", "Bahnschrift", "#FFFFFF", hl="#FFE14A", out="#5B2BD6", ow=.22, shadow=0, box=True),
    # Redes
    "impacto": _cp("Impacto", "redes", "Impact", "#FFFFFF", hl="#FF2E63", key="#FFE14A", ow=.10, shadow=.04, upper=True, anim=True),
    "pop": _cp("Pop", "redes", "Comic Sans MS", "#FFFFFF", hl="#FF8A00", key="#7CFF6B", out="#2B1055", ow=.12, shadow=.05, anim=True),
    "reel": _cp("Reel", "redes", "Impact", "#FFE14A", hl="#FFFFFF", out="#000000", ow=.11, shadow=.04, upper=True, anim=True),
    "directo": _cp("Directo", "redes", "Bahnschrift", "#FFFFFF", hl="#2EE6FF", key="#FFE14A", out="#000000", ow=.09, shadow=.04, anim=True),
    "meme": _cp("Meme", "redes", "Impact", "#FFFFFF", out="#000000", ow=.14, shadow=0, upper=True),
    "manuscrito": _cp("Manuscrito", "redes", "Segoe Print", "#FFFFFF", hl="#FFD84A", out="#000000", ow=.07, shadow=.04, anim=True),
}


def caption_style(name, vertical=True):
    p = dict(CAPTION_PRESETS.get(name) or CAPTION_PRESETS["karaoke"])
    p.pop("label", None)
    p.pop("cat", None)
    p.update(preset=name, word=True, keywords=True, size=.045 if vertical else .06)
    return p


def uid():
    return uuid.uuid4().hex[:8]


# ---------- Transcripción ----------
def decode_audio(path, start=None, seconds=None):
    """Decode any media file to 16 kHz mono float32 samples with the system FFmpeg.

    faster-whisper accepts a ready array, so its own PyAV decoder (which bundles GPL FFmpeg libraries)
    is never used and is left out of the packaged app."""
    import os
    import numpy as np
    TEMP.mkdir(parents=True, exist_ok=True)
    raw = TEMP / f"pcm_{uuid.uuid4().hex}.f32"
    args = []
    if start is not None:
        args += ["-ss", f"{start:.2f}"]
    if seconds is not None:
        args += ["-t", f"{seconds:.2f}"]
    try:
        run_ffmpeg(args + ["-i", str(path), "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-c:a", "pcm_f32le", str(raw)])
        return np.fromfile(raw, dtype=np.float32)
    finally:
        try:
            os.unlink(raw)
        except OSError:
            pass


def _whisper_model_class():
    """WhisperModel, importable even where PyAV is absent (the stand-in only satisfies faster-whisper's import)."""
    from . import av_stub
    av_stub.ensure()
    from faster_whisper import WhisperModel
    return WhisperModel


WHISPER_IDLE_S = 300          # keep the model loaded this long after a job, then give its RAM back
_whisper = {"key": None, "model": None, "timer": None}
_whisper_lock = threading.RLock()


def release_whisper():
    with _whisper_lock:
        if _whisper["timer"]:
            _whisper["timer"].cancel()
        _whisper.update(key=None, model=None, timer=None)


def _load_whisper(WhisperModel, name):
    """The loaded model, reused while the same one is asked for again (loading takes seconds and hundreds of MB)."""
    key = (WhisperModel, name)
    with _whisper_lock:
        if _whisper["timer"]:
            _whisper["timer"].cancel()
            _whisper["timer"] = None
        if _whisper["key"] != key:
            _whisper.update(key=None, model=None)        # free the old one before loading the next
            # CTranslate2's default 4 threads measured fastest for "base" on a 16-thread Ryzen (8: +10-20 %, 16: +35 %).
            _whisper.update(key=key, model=WhisperModel(name, device="cpu", compute_type="int8"))
        return _whisper["model"]


def _release_whisper_later():
    with _whisper_lock:
        if _whisper["timer"]:
            _whisper["timer"].cancel()
        timer = threading.Timer(WHISPER_IDLE_S, release_whisper)
        timer.daemon = True
        timer.start()
        _whisper["timer"] = timer


def transcribe(aid, upd, language=None, model=None):
    try:
        WhisperModel = _whisper_model_class()
    except ImportError:
        raise RuntimeError("Falta faster-whisper. Ejecutá install.bat de nuevo o: pip install faster-whisper")
    a = one("SELECT * FROM assets WHERE id=?", (aid,))
    upd(2, "Extrayendo audio…")
    audio = decode_audio(a["path"])
    upd(8, "Cargando modelo de IA (la primera vez se descarga)…")
    m = _load_whisper(WhisperModel, model or WHISPER_MODEL)
    try:
        segment_rows, word_rows, n, info = _run_transcription(m, audio, language, a, upd)
    finally:
        _release_whisper_later()
    detected_language = getattr(info, "language", None)
    replace_transcription(aid, segment_rows, word_rows, detected_language)
    return {"segments": n, "language": detected_language}


def transcribe_range(path, start, seconds, upd, language=None, model=None):
    """Text said between `start` and `start + seconds` (nothing is stored): enough to know what a clip is about."""
    try:
        WhisperModel = _whisper_model_class()
    except ImportError:
        raise RuntimeError("Falta faster-whisper. Ejecutá install.bat de nuevo o: pip install faster-whisper")
    upd(5, "Escuchando el clip…")
    audio = decode_audio(path, start=start, seconds=seconds)
    upd(20, "Cargando modelo de IA (la primera vez se descarga)…")
    m = _load_whisper(WhisperModel, model or WHISPER_MODEL)
    try:
        segs, _ = m.transcribe(audio, language=language or None, vad_filter=True, beam_size=1)
        out = []
        for sg in segs:
            if sg.text.strip():
                out.append(sg.text.strip())
            upd(25 + 70 * min(1, sg.end / max(1, seconds)), "Entendiendo de qué trata…")
    finally:
        _release_whisper_later()
    return " ".join(out)


def _run_transcription(m, audio, language, a, upd):
    aid = a["id"]
    segs, info = m.transcribe(audio, language=language or None, vad_filter=True, beam_size=1, word_timestamps=True)
    dur = max(1, a["duration_ms"] / 1000)
    n = 0
    segment_rows, word_rows = [], []
    for s in segs:
        text = s.text.strip()
        if not text:
            continue
        conf = max(0.0, min(1.0, math.exp(s.avg_logprob))) if s.avg_logprob is not None else 0.7
        segment_rows.append((aid, int(s.start * 1000), int(s.end * 1000), text, conf))
        for w in (s.words or []):
            wt = w.word.strip()
            if wt:
                word_rows.append((aid, int(w.start * 1000), int(w.end * 1000), wt, float(w.probability or 0)))
        n += 1
        upd(10 + 90 * min(1, s.end / dur), f"Transcribiendo… {n} frases")
    return segment_rows, word_rows, n, info


def detect_language(aid, upd, model=None):
    """Detect the language of an existing transcript without replacing its text."""
    try:
        WhisperModel = _whisper_model_class()
    except ImportError as e:
        raise RuntimeError("Falta faster-whisper. Ejecutá install.bat de nuevo.") from e
    a = one("SELECT * FROM assets WHERE id=?", (aid,))
    first = one("SELECT start_ms FROM segments WHERE asset_id=? ORDER BY start_ms LIMIT 1", (aid,))
    start = max(0, (first["start_ms"] / 1000 - 2) if first else 0)
    upd(5, "Preparando una muestra para detectar el idioma…")
    audio = decode_audio(a["path"], start=start, seconds=30)
    upd(20, "Detectando el idioma del audio…")
    m = _load_whisper(WhisperModel, model or WHISPER_MODEL)
    try:
        _, info = m.transcribe(audio, language=None, vad_filter=True, beam_size=1)
    finally:
        _release_whisper_later()
    detected_language = getattr(info, "language", None)
    if not detected_language:
        raise RuntimeError("No pude detectar el idioma. Elegilo en Ajustes > Idioma del audio.")
    ex("UPDATE assets SET detected_language=? WHERE id=?", (detected_language, aid))
    return {"language": detected_language}


def load_argos():
    """Import Argos Translate's translate module with caption-friendly sentence splitting.

    Argos imports Stanza (needs PyTorch) and MiniSBD (AGPL-3.0) at import time; the packaged app ships
    neither, so `argos_compat` registers stand-ins first and replaces the sentencizer with a punctuation
    split. Raises RuntimeError with a message that fits how the app was installed."""
    import os
    os.environ["ARGOS_CHUNK_TYPE"] = "MINISBD"   # before argostranslate.settings is first imported
    from . import argos_compat
    argos_compat.ensure_stubs()
    try:
        import argostranslate.sbd as sbd
        import argostranslate.translate as translate
        argos_compat.patch(translate, sbd)
    except ImportError as e:
        if getattr(sys, "frozen", False):
            raise RuntimeError("El traductor de subtítulos no se pudo cargar en esta instalación. "
                               "Reinstalá ClipForge Studio con la última versión.") from e
        raise RuntimeError("Falta Argos Translate. Ejecutá install.bat para actualizar los componentes de IA.") from e
    return translate


def _repetitive(text):
    """A short word set repeated many times, or one fragment repeated 4+ times back to back."""
    compact = re.sub(r"[^a-záéíóúüñ]", "", text.lower())
    words = re.findall(r"[\w']+", text.lower())
    return (len(words) >= 5 and len(set(words)) <= 2) or bool(re.search(r"(.{4,})\1{3,}", compact))


def translation_looks_broken(source, translated):
    """True for model failures: runaway length, or repetition the original phrase does not have.

    Speakers do repeat themselves ("okay, okay, okay, okay"), so repetition only counts as a failure when the
    source is not repetitive itself."""
    if len(translated) > max(80, len(source) * 5):
        return True
    return _repetitive(translated) and not _repetitive(source)


def translate_lines(texts, source, target, upd):
    """Translate caption phrases locally, downloading the language package on first use."""
    if source == target:
        return list(texts)
    upd(1, "Cargando el motor de traducción local…")
    translate = load_argos()
    import argostranslate.package as package

    # Argos currently publishes a broken es→en 1.9 package that repeats
    # "mainstream" indefinitely. Use Argos' archived official 1.0 package,
    # and remove only the broken es→en package from its model store.
    if source == "es" and target == "en":
        installed = [p for p in package.get_installed_packages()
                     if p.from_code == "es" and p.to_code == "en"]
        if not any(p.package_version == "1.0" for p in installed):
            upd(3, "Reemplazando el modelo español→inglés defectuoso…")
            for p in installed:
                package.uninstall(p)
            import tempfile
            from pathlib import Path
            from urllib.request import urlretrieve
            url = "https://data.argosopentech.com/argospm/v1/translate-es_en-1_0.argosmodel"
            try:
                with tempfile.TemporaryDirectory(prefix="clipforge-argos-") as tmp:
                    model_path = Path(tmp) / "translate-es_en-1_0.argosmodel"
                    urlretrieve(url, model_path)
                    package.install_from_path(model_path)
            except Exception as e:
                raise RuntimeError(
                    "No pude instalar el modelo español→inglés corregido. Conectate a internet e intentá de nuevo."
                ) from e
        # Argos caches installed language routes in-process; refresh it so a
        # server that was already running stops using the removed 1.9 model.
        import importlib
        translate = importlib.reload(translate)
        from . import argos_compat
        argos_compat.patch(translate)   # the reload re-imports the original sentencizers

    def route_for():
        src = translate.get_language_from_code(source)
        dst = translate.get_language_from_code(target)
        return src.get_translation(dst) if src and dst else None

    route = route_for()
    if route is None:
        upd(5, "Preparando el modelo de traducción local (solo la primera vez)…")
        try:
            package.update_package_index()
        except Exception as e:
            raise RuntimeError("No pude consultar los modelos de traducción. Conectate a internet e intentá de nuevo.") from e
        model = next((p for p in package.get_available_packages()
                      if p.from_code == source and p.to_code == target), None)
        if model is None:
            raise RuntimeError(f"No encontré un modelo de traducción de {source} a {target}.")
        try:
            package.install_from_path(model.download())
        except Exception as e:
            raise RuntimeError("No pude descargar el modelo de traducción. Conectate a internet e intentá de nuevo.") from e
        route = route_for()
    if route is None:
        raise RuntimeError(f"No quedó disponible la traducción de {source} a {target}.")

    output = []
    total = max(1, len(texts))
    for i, text in enumerate(texts):
        translated = route.translate(text) if text.strip() else text
        # The currently published Argos es→en package is known to emit an
        # infinite-looking "mainstream" token loop. Never let corrupt model
        # output turn into persisted caption clips.
        if translation_looks_broken(text, translated):
            raise RuntimeError(
                "La traducción local devolvió texto defectuoso (el modelo de Argos está fallando). "
                "No guardé los subtítulos nuevos. Usa ‘Igual al audio’ por ahora; puedes borrar los subtítulos "
                "incorrectos ya creados y volver a generarlos cuando actualicemos el modelo."
            )
        output.append(translated)
        upd(10 + 90 * (i + 1) / total, f"Traduciendo subtítulos… {i + 1}/{len(texts)}")
    return output


def caption_lines(aid, a_ms, b_ms, vertical=True):
    """Agrupa las palabras de [a_ms,b_ms] en líneas cortas. Devuelve [{src_start, src_end, words:[[txt,s,e]]}] (s/e relativos a src_start, en segundos)."""
    max_chars, max_words = (24, 4) if vertical else (38, 7)
    ws = q("SELECT * FROM words WHERE asset_id=? AND start_ms>=? AND start_ms<? ORDER BY start_ms", (aid, a_ms - 100, b_ms))
    lines, line = [], []

    def flush():
        if line:
            s0 = line[0][1]
            lines.append({"src_start": s0 / 1000, "src_end": (line[-1][2] + 80) / 1000,
                          "words": [[w[0], round((w[1] - s0) / 1000, 3), round((w[2] - s0) / 1000, 3)] for w in line]})
            line.clear()
    for w in ws:
        rel = [w["text"], max(a_ms, w["start_ms"]), min(b_ms, w["end_ms"])]
        if rel[2] <= rel[1]:
            rel[2] = rel[1] + 150
        chars = len(" ".join(x[0] for x in line)) + 1 + len(rel[0])
        if line and (chars > max_chars or len(line) >= max_words or rel[1] - line[-1][2] > 600 or line[-1][0][-1:] in ".?!"):
            flush()
        line.append(rel)
    flush()
    return lines


# ---------- Puntuación ----------
def label_for(total):
    return "alto" if total >= 70 else "medio" if total >= 40 else "bajo"


def score_window(segs, a, b, tmin, tmax, has_tr=True):
    dur = (b - a) / 1000
    inside = [s for s in segs if s["end_ms"] > a and s["start_ms"] < b]
    text = " ".join(s["text"] for s in inside)
    words = len(text.split())
    reasons, pen = [], 0
    # gancho
    first = inside[0]["text"] if inside else ""
    low = first.lower()
    hook = 5
    if "?" in first or "¿" in first:
        hook += 8; reasons.append("Empieza con una pregunta")
    if HOOK_PATTERN.search(low):
        hook += 7; reasons.append("Usa palabras de gancho")
    if re.search(r"\d", first):
        hook += 3; reasons.append("Incluye un número")
    if len(first.split()) <= 14:
        hook += 2
    if "!" in first:
        hook += 2
    hook = min(25, hook)
    # ritmo
    speech = sum(min(s["end_ms"], b) - max(s["start_ms"], a) for s in inside) / 1000
    ratio = speech / dur if dur else 0
    wps = words / speech if speech else 0
    close = 1 - min(1, abs(wps - 2.8) / 2.5)
    rhythm = 20 * (0.5 * close + 0.5 * min(1, ratio / 0.85))
    reasons.append(f"Ritmo de {wps:.1f} palabras/seg con {ratio * 100:.0f}% de habla")
    # duración
    if tmin <= dur <= tmax:
        dscore = 15
    else:
        diff = (tmin - dur) if dur < tmin else (dur - tmax)
        dscore = 15 * max(0, 1 - diff / max(tmax, 1))
    reasons.append(f"Dura {dur:.0f}s (objetivo {tmin:.0f}–{tmax:.0f}s)")
    # claridad
    clarity = 4
    if text.strip()[-1:] in ".?!…":
        clarity += 8; reasons.append("Termina en frase completa")
    if inside:
        clarity += 8 * (sum(s["confidence"] or 0.7 for s in inside) / len(inside))
    clarity = min(20, clarity)
    ready = 3 + (5 if has_tr else 0) + 2
    # penalizaciones
    if inside and inside[0]["start_ms"] - a > 1500:
        pen += 5; reasons.append("Silencio largo al inicio (-5)")
    gaps = [inside[i + 1]["start_ms"] - inside[i]["end_ms"] for i in range(len(inside) - 1)]
    if gaps and max(gaps) > 3000:
        pen += 5; reasons.append("Pausa larga dentro del clip (-5)")
    if inside and sum(s["confidence"] or 0.7 for s in inside) / len(inside) < 0.5:
        pen += 5; reasons.append("Transcripción poco segura, revisá subtítulos (-5)")
    if dur < 8:
        pen += 10
    parts = {"gancho": round(hook), "ritmo": round(rhythm), "duracion": round(dscore),
             "claridad": round(clarity), "listo": ready, "penalizacion": -pen}
    total = max(0, min(100, sum(parts.values())))
    return total, parts, reasons, text


def _ends(t):
    return t.strip()[-1:] in ".?!…"


HEATMAP_MAX_BONUS = 8  # points; the transcript score stays the main signal (hook 25, rhythm 20, ...)


def clean_heatmap(heatmap):
    """YouTube's "most replayed" curve as [(start_s, end_s, value 0..1)]; anything malformed is dropped."""
    out = []
    for p in heatmap if isinstance(heatmap, list) else []:
        try:
            a, b, v = float(p["start_time"]), float(p["end_time"]), float(p["value"])
        except (KeyError, TypeError, ValueError):
            continue
        if b > a and 0 <= v <= 1:
            out.append((a, b, v))
    return out


def heatmap_bonus(points, a_ms, b_ms):
    """Bounded bonus (0..HEATMAP_MAX_BONUS) for a window whose time-weighted replay value is above the midpoint."""
    a, b = a_ms / 1000, b_ms / 1000
    if not points or b <= a:
        return 0
    covered = sum(max(0, min(y, b) - max(x, a)) for x, y, _ in points)
    if covered <= 0:
        return 0
    mean = sum(max(0, min(y, b) - max(x, a)) * v for x, y, v in points) / covered
    return round(HEATMAP_MAX_BONUS * max(0, (mean - .5) / .5))


def pick_clips(segs, count, tmin, tmax, avoid=(), heatmap=None):
    """Genera candidatos, los puntúa y elige los mejores sin solaparse.
    heatmap (optional, from yt-dlp info) adds a small bonus to windows that overlap the most replayed parts."""
    heat = clean_heatmap(heatmap)
    def candidates(strict):
        out = []
        for i, s in enumerate(segs):
            if strict and i > 0 and not _ends(segs[i - 1]["text"]) and s["start_ms"] - segs[i - 1]["end_ms"] < 800:
                continue
            a = max(0, s["start_ms"] - 150)
            for j in range(i, len(segs)):
                b = segs[j]["end_ms"] + 200
                d = (b - a) / 1000
                if d > tmax:
                    break
                if d >= tmin and (not strict or _ends(segs[j]["text"])):
                    out.append((a, b))
        return out

    cands = candidates(True)
    if len(cands) < count * 3:
        cands += candidates(False)
    scored = []
    for a, b in set(cands):
        if any(a < y and b > x for x, y in avoid):
            continue
        total, parts, reasons, text = score_window(segs, a, b, tmin, tmax)
        bonus = heatmap_bonus(heat, a, b)
        if bonus:
            parts["repeticiones"] = bonus
            reasons.append(f"Tramo muy repetido por la audiencia (+{bonus})")
            total = min(100, total + bonus)
        scored.append({"start_ms": a, "end_ms": b, "total": total, "parts": parts, "reasons": reasons, "text": text})
    scored.sort(key=lambda c: -c["total"])
    chosen = []
    for c in scored:
        if all(c["start_ms"] >= x["end_ms"] or c["end_ms"] <= x["start_ms"] for x in chosen):
            chosen.append(c)
        if len(chosen) >= count:
            break
    return chosen


def fallback_windows(path, duration_ms, count, tmin, tmax, avoid=()):
    """Sin transcripción: elige ventanas con más habla/sonido usando detección de silencios."""
    sil = silences(path)
    win = int((tmin + tmax) / 2 * 1000)
    out = []
    t = 0
    while t + win <= duration_ms:
        a, b = t, t + win
        if not any(a < y and b > x for x, y in avoid):
            quiet = sum(max(0, min(e * 1000, b) - max(s * 1000, a)) for s, e in sil)
            sp = 1 - quiet / win
            out.append({"start_ms": a, "end_ms": b, "total": int(25 + 45 * sp), "text": "",
                        "parts": {"habla": round(sp * 100)},
                        "reasons": [f"{sp * 100:.0f}% del tramo tiene sonido (sin transcripción)"]})
        t += win // 2
    out.sort(key=lambda c: -c["total"])
    chosen = []
    for c in out:
        if all(c["start_ms"] >= x["end_ms"] or c["end_ms"] <= x["start_ms"] for x in chosen):
            chosen.append(c)
        if len(chosen) >= count:
            break
    return chosen


def title_from(text, n=8):
    w = text.split()
    t = " ".join(w[:n]).strip(" ,.;:¿?¡!")
    return (t[:1].upper() + t[1:]) if t else "Clip"
