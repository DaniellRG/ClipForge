"""Local catchy-title generator: no model, no network.

`analyze(name, text)` pulls the topic and the hooks (money, "X vs Y", duration, first-person verb, emotional
words, a superlative phrase) out of the video name and the transcript. `generate(name, text, seed)` fills a
library of Spanish formulas with them. Everything is pure and deterministic for (input, seed)."""
import re

TYPES = ("Curiosidad", "Reto/Experimento", "Dinero", "Comparación", "Advertencia", "Pregunta", "Lista/Top", "Reacción")
MIN_LEN, MAX_LEN, PAGE = 30, 70, 12

# ---------- vocabulary ----------

# noun -> (gender, plural, default verb for that kind of thing)
_LEX = {}
for _g, _pl, _verb, _words in (
        ("f", False, "Abrí", "caja box mystery-box"), ("f", True, "Abrí", "cajas boxes"),
        ("m", False, "Abrí", "sobre paquete pack"), ("m", True, "Abrí", "sobres paquetes packs"),
        ("f", False, None, "carta tarjeta moneda historia casa tienda marca app cámara computadora laptop "
                           "tablet consola playstation xbox nintendo pizza hamburguesa comida cuenta empresa "
                           "idea rutina dieta receta aventura carrera prueba experiencia colección suscripción "
                           "bicicleta moto camioneta habitación cocina oficina escuela ciudad playa isla "
                           "mochila bolsa ropa zapatilla herramienta máquina impresora pantalla televisión"),
        ("f", True, None, "cartas tarjetas monedas historias casas tiendas marcas apps cámaras zapatillas "
                          "herramientas máquinas recetas ideas"),
        ("m", False, None, "juego videojuego coche carro auto celular teléfono móvil iphone android samsung ipad "
                           "mac pc reloj producto trabajo proyecto negocio canal video vídeo reto desafío "
                           "experimento viaje plan truco secreto sistema método curso libro disco regalo "
                           "restaurante hotel mercado barrio proceso resultado error momento día tour set "
                           "setup equipo auricular teclado ratón monitor robot dron"),
        ("m", True, None, "juegos videojuegos coches carros autos celulares teléfonos productos trucos secretos "
                          "regalos errores"),
):
    for _w in _words.split():
        _LEX[_w.replace("-", " ")] = (_g, _pl, _verb)

_TRANS_VERBS = {"probé", "abrí", "compré", "usé", "armé", "construí", "comí", "vendí", "encontré", "descubrí",
                "cociné", "pedí", "reparé", "desmonté", "mejoré", "fabriqué", "visité", "recorrí", "regalé"}
_OTHER_VERBS = {"gasté", "viví", "dormí", "jugué", "hice", "fui", "pasé", "sobreviví", "pagué", "gané", "perdí",
                "aposté", "intenté", "cambié", "entrené", "grabé", "edité", "empecé", "terminé", "mandé"}
_SAFE_TRANSCRIPT_VERBS = {"probé", "abrí", "compré", "usé", "pedí", "encontré", "descubrí"}

_CONNECT = {"de", "del", "con", "en", "para", "por", "sin", "y", "e", "o", "a", "al", "la", "el", "los", "las",
            "un", "una", "unos", "unas", "que", "mi", "tu", "su", "lo", "se", "vs", "contra", "durante", "sobre"}
_PROPER_PREFIX = {"nueva", "nuevo", "san", "santa", "new", "los", "las", "el", "la", "monte", "puerto"}
_NOISE_SEG = re.compile(r"^\W*(clip|parte|part|short|shorts|ep|episodio|cap|capítulo|capitulo|official|oficial|"
                        r"video|vídeo|final|trailer|full|hd|4k|copia|copy|v\d+)?\W*\d*\W*$", re.I)
_JUNK_NAME = re.compile(r"^(vid|img|mov|pxl|dsc|mvi|screen ?recording|screenrecording|grabaci[oó]n|captura|untitled|"
                        r"sin t[ií]tulo|video|v[ií]deo|clip|final|new|nuevo|export|render|output|whatsapp)\b"
                        r"[\s_\-.:\d]*$", re.I)
# A name made only of these words (plus numbers and dates) says nothing about the clip.
_GENERIC_WORDS = {"stream", "streams", "directo", "live", "gameplay", "partida", "video", "vídeo", "clip", "clips",
                  "grabación", "grabacion", "pantalla", "screen", "recording", "captura", "de", "del", "mi", "my",
                  "nuevo", "new", "final", "parte", "part", "highlights", "momentos", "vod", "twitch", "kick", "youtube"}
_EXT = re.compile(r"\.(mp4|mov|mkv|webm|avi|m4v|mpg|mpeg|flv|wmv|mp3|wav|m4a|jpg|jpeg|png|gif)$", re.I)
_FIXES = {"mistery": "Mystery", "misterybox": "Mystery Box", "mysterybox": "Mystery Box", "pokemon": "Pokémon",
          "youtuber": "YouTuber"}
_MONEY_TOKEN = (r"(?:US\$|U\$S|\$|€|£)\s?\d[\d.,]*(?:\s?(?:mil|k|millones|M)\b)?"
                r"|\d[\d.,]*\s?(?:dólares|dolares|pesos|euros|usd|soles|reales|mil pesos)\b")
_MONEY = re.compile(_MONEY_TOKEN, re.I)
_VS = r"(?:vs\.?|versus|contra)"
_MONEY_VS = re.compile(rf"({_MONEY_TOKEN})\s*{_VS}\s*({_MONEY_TOKEN})", re.I)
_VS_SPLIT = re.compile(rf"\s+{_VS}\s+", re.I)
_DURATION = re.compile(r"(?:\b(por|durante|en|de)\s+)?\b(\d+)\s*(días|dias|día|dia|horas|hora|semanas|semana|meses|mes|"
                       r"años|año|minutos|minuto|segundos)\b", re.I)
_WOW = (("no puede ser", "No puede ser"), (r"no lo puedo creer|no lo creo", "No lo puedo creer"),
        (r"incre[ií]ble", "Increíble"), (r"qu[eé] locura|locur[ao]", "Qué locura"), (r"\bwow\b", "Wow"),
        (r"no me lo esperaba", "No me lo esperaba"), (r"d[ií]os m[ií]o", "Dios mío"))
_ART = {("m", False): "el", ("f", False): "la", ("m", True): "los", ("f", True): "las"}
_INDEF = {"un": ("m", False), "una": ("f", False), "unos": ("m", True), "unas": ("f", True)}
_DEF = {"el": ("m", False), "la": ("f", False), "los": ("m", True), "las": ("f", True)}
_POSS = {"mi", "mis", "tu", "tus", "su", "sus", "este", "esta", "estos", "estas", "nuestro", "nuestra"}
_STOP = set("""el la los las un una unos unas de del al y e o u a en con por para sin sobre entre que se lo le les me te
nos mi tu su mis tus sus es son era fue ser estar está están muy más menos pero como cuando donde porque si no sí ya
hay he ha han hoy aquí esto eso esta este estos estas ese esa algo todo todos todas bien mal también tengo tiene
tienen vamos voy va van puedo puede quiero quiere hacer hace cosa cosas vez veces después antes ahora entonces así
bueno vale pues hombre mira ahí allí""".split())


def _norm(s):
    return re.sub(r"[^\wáéíóúüñ]+", " ", s.lower()).strip()


def _sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.?!…])\s+|\n+", text or "") if s.strip()]


# ---------- name cleaning ----------

def _clean_name(name):
    s = _EXT.sub("", (name or "").strip())
    s = re.sub(r"[_ ]+", " ", s)
    s = re.sub(r"\[[^\]]*\]|\([^)]*\)|#\w+", " ", s)
    segs = [_EXT.sub("", x.strip()) for x in re.split(r"\s[|—–•]\s|\s-\s|\s[|—–•]|[|—–•]\s", s) if x.strip()]
    keep = [x for x in segs if not _NOISE_SEG.match(x)]
    if len(keep) > 1:  # a trailing channel name is dropped, a trailing segment with an amount or a vs is kept
        keep = [keep[0]] + [x for x in keep[1:] if re.search(r"\d|\bvs\b", x, re.I)]
    s = " ".join(keep) if keep else ""
    s = re.sub(r"\b(clip|parte|part|ep|episodio)\s*\d+\s*$", "", s, flags=re.I)
    s = re.sub(r"\s+", " ", s).strip(" -–—|:,.")
    if s.isupper() and len(s) > 4:
        s = s.lower()
    s = " ".join(_FIXES.get(w.lower(), w) for w in s.split())
    return s


def _tidy_case(text):
    """Title-cased names ("Cartas Pokémon") keep proper nouns but lose the capital on the plain head noun."""
    w = text.split()
    caps = sum(1 for x in w if x[:1].isupper())
    if len(w) < 3 or caps < len(w) * 0.6:
        return text
    for i in range(1, len(w)):
        low = w[i].lower()
        if low in _CONNECT and w[i][:1].isupper():
            w[i] = low
    for i in range(1, len(w) - 1):
        if w[i - 1].lower() in ("de", "del", "con", "para", "sobre") and w[i][:1].isupper() \
                and w[i + 1][:1].isupper() and w[i].lower() not in _PROPER_PREFIX and w[i].isalpha() \
                and not w[i].isupper() and not re.search(r"[a-záéíóú][A-Z]", w[i]):
            w[i] = w[i].lower()
    return " ".join(w)


def _strip_dangling(s):
    s = re.sub(r"\s+", " ", s).strip(" ,.;:-–—")
    while True:
        m = re.search(r"\s+(de|del|con|por|en|a|y|para|vs|contra|durante)$", s, re.I)
        if not m:
            break
        s = s[:m.start()].rstrip(" ,.;:-–—")
    return re.sub(r"^(de|con|por|en|a|y|para)\s+", "", s, flags=re.I)


def _money_value(tok):
    m = re.search(r"\d[\d.,]*", tok)
    if not m:
        return 0.0
    n = m.group(0).rstrip(".,")
    if re.search(r"[.,]\d{3}(?!\d)", n):
        n = re.sub(r"[.,]", "", n)
    else:
        n = n.replace(",", ".")
    try:
        v = float(n)
    except ValueError:
        return 0.0
    low = tok.lower()
    return v * (1_000_000 if "millones" in low else 1000 if re.search(r"\b(mil|k)\b", low) else 1)


def _gender(text):
    """(gender, plural, default verb) of the head noun of a noun phrase, or None when unsure."""
    head = re.split(r"\s+(?:de|del|con|en|para|por|sin|y)\s+", text, maxsplit=1)[0]
    toks = [t for t in re.findall(r"[\wáéíóúüñ]+", head.lower())
            if not t.isdigit() and t not in ("pro", "max", "plus", "ultra", "mini", "air", "se")]
    for i in range(len(toks) - 1, -1, -1):
        if i and f"{toks[i - 1]} {toks[i]}" in _LEX:
            return _LEX[f"{toks[i - 1]} {toks[i]}"]
        if toks[i] in _LEX:
            return _LEX[toks[i]]
    if toks:
        last = toks[-1]
        if re.search(r"(ción|sión|dad|tad|tud)$", last):
            return ("f", False, None)
        if re.search(r"(miento|aje|ismo)$", last):
            return ("m", False, None)
    return None


def _build_topic(text, det=None):
    """Topic record: text, the (with article or determiner), short and the_short."""
    text = _tidy_case(text)
    g = _gender(text)
    the = None
    if det in _DEF or det in _INDEF:
        the = f"{_ART[_DEF.get(det) or _INDEF[det]]} {text}"
    elif det in _POSS:
        the = text = f"{det} {text}"
    elif g:
        the = f"{_ART[(g[0], g[1])]} {text}"
    head = re.split(r"\s+(?:de|del)\s+", text, maxsplit=1)[0]
    short = head if " " in head.strip() and head != text and len(head) >= 4 else text
    if the and short != text:
        the_short = the[: len(the) - len(text)] + short
    else:
        the_short = the
    return {"text": text, "the": the, "short": short, "the_short": the_short, "verb": g[2] if g else None}


def _topic_from_transcript(text):
    caps = {}
    words = {}
    for s in _sentences(text):
        toks = re.findall(r"[\wáéíóúüñ]+", s)
        for i, t in enumerate(toks):
            low = t.lower()
            if len(low) < 5 or low in _STOP or low.isdigit():
                continue
            words[low] = words.get(low, 0) + 1
            if i and t[:1].isupper():
                caps[t] = caps.get(t, 0) + 1
    pool = {w: c * (1.5 if w.capitalize() in caps else 1) for w, c in words.items()}
    if not pool:
        return None
    best = sorted(pool.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
    return best


# ---------- what the clip says ----------
_PHRASE_JOIN = {"de", "del"}
_WORD = re.compile(r"[\wáéíóúüñÁÉÍÓÚÜÑ]+")


def _content_word(low):
    return len(low) >= 4 and low not in _STOP and not low.isdigit()


def _key_phrase(sents):
    """The most repeated phrase of 1-3 content words ("cueva del dragón"), or None."""
    counts = {}
    for snt in sents:
        toks = [t.lower() for t in _WORD.findall(snt)]
        for i in range(len(toks)):
            for n in (1, 2, 3):
                g = toks[i:i + n]
                if len(g) < n or not _content_word(g[0]) or not _content_word(g[-1]):
                    continue
                if any(not _content_word(w) and w not in _PHRASE_JOIN for w in g[1:-1]):
                    continue
                counts[" ".join(g)] = counts.get(" ".join(g), 0) + 1
    best = None
    for ph, c in counts.items():
        words = sum(1 for w in ph.split() if _content_word(w))
        if words > 1 and c < 2:
            continue
        score = c * (1 + 0.6 * (words - 1))
        if not best or score > best[0] or (score == best[0] and len(ph) > len(best[1])):
            best = (score, ph)
    if not best or best[0] < 2:
        return None
    return _as_said(best[1], sents)


def _as_said(phrase, sents):
    """The phrase with the capitals it was said with most often inside a sentence ("Minecraft hardcore")."""
    forms = {}
    pat = re.compile(r"(?<![\wáéíóúüñ])" + re.escape(phrase) + r"(?![\wáéíóúüñ])", re.I)
    for snt in sents:
        for m in pat.finditer(snt):
            if m.start() > 0:
                forms[m.group(0)] = forms.get(m.group(0), 0) + 1
    return max(forms, key=lambda f: (forms[f], f)) if forms else phrase


def _names(sents):
    """Proper names said in the clip (capitalised inside a sentence), most frequent first."""
    seen = {}
    for snt in sents:
        toks = _WORD.findall(snt)
        run = []
        for i, t in enumerate(toks + [""]):
            if i and t[:1].isupper() and len(t) >= 3 and t.lower() not in _STOP:
                run.append(t)
                continue
            if run:
                seen[" ".join(run)] = seen.get(" ".join(run), 0) + 1
                run = []
    return [n for n, _ in sorted(seen.items(), key=lambda kv: (-kv[1], kv[0]))]


def _strong_line(sents):
    """A short line worth quoting: an exclamation or a surprise, 3-10 words, without its marks."""
    best = None
    for snt in sents:
        line = snt.strip().strip("¡!¿?.…").strip()
        n = len(line.split())
        if not 3 <= n <= 10:
            continue
        low = line.lower()
        score = (2 if "!" in snt else 0) + (1 if any(re.search(pat, low) for pat, _ in _WOW) else 0)
        if score and (not best or (score, -n) > best[0]):
            best = ((score, -n), line[0].upper() + line[1:])
    return best[1] if best else None


def _asked(sents):
    """A question said in the clip, 3-10 words, as «¿...?»."""
    for snt in sents:
        if snt.rstrip().endswith("?") and 3 <= len(snt.split()) <= 10:
            q = snt.strip().lstrip("¿").rstrip("?").strip()
            return f"¿{q[0].upper()}{q[1:]}?"
    return None


def content(text):
    """What a transcript is about: key phrase, names, a line to quote and a question asked."""
    sents = _sentences(text)
    return {"phrase": _key_phrase(sents), "names": _names(sents), "quote": _strong_line(sents), "question": _asked(sents)}


def _article(phrase):
    head = phrase.split()[0].lower()
    plural = head.endswith("s")
    stem = head[:-1] if plural else head
    if stem.endswith(("a", "ción", "sión", "dad")):
        return "las" if plural else "la"
    if stem[-1:].isalpha():
        return "los" if plural else "el"        # masculine is the usual default ("el jefe final")
    return None



def analyze(name, text="", described=False):
    """Everything the formulas can use, from the video name (strongest) and the transcript.

    `described`: `name` is what the user typed the clip is about, so it is never junk and gets an article."""
    clean = _clean_name(name)
    junk = (not clean) or _JUNK_NAME.match(clean) or len(re.findall(r"[A-Za-zÁÉÍÓÚáéíóúñÑ]", clean)) < 3
    junk = junk or all(w in _GENERIC_WORDS for w in re.findall(r"[^\W\d_]+", clean.lower()))
    junk = junk and not (described and clean)
    money, vs, rest = [], [], "" if junk else clean
    m = _MONEY_VS.search(rest)
    if m:
        vs = [m.group(1).strip(), m.group(2).strip()]
        rest = rest[:m.start()] + " " + rest[m.end():]
    money = [x.group(0).strip() for x in _MONEY.finditer(clean if not junk else "")]
    rest = _MONEY.sub(" ", rest)
    if not vs:
        sides = _VS_SPLIT.split(rest)
        if len(sides) == 2 and all(1 <= len(x.split()) <= 4 for x in sides):
            vs = [x.strip(" ,.:;") for x in sides]
    top_n = None
    mt = re.search(r"\btop\s*(\d+)\b\s*(?:mejores|peores)?", rest, re.I)
    if mt:
        top_n = int(mt.group(1))
        rest = rest[:mt.start()] + " " + rest[mt.end():]
    dur = dur_phrase = None
    md = _DURATION.search(rest)
    if md:
        dur = f"{md.group(2)} {md.group(3).lower().replace('dias', 'días').replace('dia', 'día')}"
        dur_phrase = f"{(md.group(1) or 'por').lower() if (md.group(1) or '').lower() in ('por', 'durante') else 'por'} {dur}"
        rest = rest[:md.start()] + " " + rest[md.end():]
    rest = _strip_dangling(rest)
    verb = None
    w = rest.split()
    if w and w[0].lower() in _TRANS_VERBS | _OTHER_VERBS:
        verb = w[0].capitalize() if w[0].lower() in _TRANS_VERBS else None
        rest = _strip_dangling(" ".join(w[1:]))
    elif w and re.search(r"(ando|iendo|yendo)$", w[0].lower()) and len(w) > 1:
        rest = _strip_dangling(" ".join(w[1:]))
    rest = re.sub(r"^(en|a|de|con)\s+", "", rest, flags=re.I)
    det = None
    w = rest.split()
    if len(w) > 1 and w[0].lower() in set(_DEF) | set(_INDEF) | _POSS:
        det, rest = w[0].lower(), " ".join(w[1:])
    topic_text = rest
    if vs and not money:
        topic_text = f"{vs[0]} vs {vs[1]}"
        det = None
    said = content(text)
    spoken = described
    if described and topic_text and det is None and not _gender(topic_text):
        det = _article(topic_text)
    if not topic_text and said["phrase"]:
        topic_text, det, spoken = said["phrase"], _article(said["phrase"]), True
    if not topic_text:
        topic_text = _topic_from_transcript(text) or "este video"
        det = "este" if topic_text == "este video" else None
        if topic_text == "este video":
            topic_text = "video"
    t = _build_topic(topic_text, det)
    versus = bool(vs and not money)
    if versus:
        t["the"] = t["the_short"] = None
    if t["text"] == "este video":
        t["the"] = t["text"]
    # transcript signals
    low = (text or "").lower()
    wow = next((label for pat, label in _WOW if re.search(pat, low)), None)
    best = None
    mb = re.search(r"\b(el|la|los|las)\s+([a-záéíóúñ]{3,})\s+más\s+([a-záéíóúñ]{3,})\b", low)
    if mb and mb.group(2) not in _STOP and mb.group(3) not in _STOP:
        best = mb.group(0)
    if not verb:
        tv = re.findall(r"\b(" + "|".join(_SAFE_TRANSCRIPT_VERBS) + r")\b", low)
        if tv and t["verb"] is None and not junk:
            verb = None  # a verb in the transcript is too unreliable to attach to the name's topic
    if not verb and t["verb"]:
        verb = t["verb"]
    if not money and text:
        money = [x.group(0).strip() for x in _MONEY.finditer(text)][:2]
    return {"clean": clean, "topic": t["text"], "topic_short": t["short"], "the": t["the"], "the_short": t["the_short"],
            "money": money, "vs": vs, "duration": dur, "duration_phrase": dur_phrase, "verb": verb, "top_n": top_n,
            "wow": wow, "best": best, "versus": versus,
            "personal": det in _POSS or topic_text == "video", "spoken": spoken, "named": not junk,
            "quote": said["quote"], "question": said["question"],
            "name": next((n for n in said["names"] if n.lower() not in t["text"].lower()), None)}


# ---------- formulas ----------
# (type, template). `{topic}` / `{the}` come in a full and a short form; the other slots are listed in analyze().
FORMULAS = [
    # Curiosidad
    ("Curiosidad", "{topic}: lo que nadie te cuenta"),
    ("Curiosidad", "Nadie esperaba lo que pasó con {the}"),
    ("Curiosidad", "Lo que descubrí en {the} me dejó sin palabras"),
    ("Curiosidad", "El detalle de {the} que casi nadie nota"),
    ("Curiosidad", "Esto es lo que realmente pasa con {the}"),
    ("Curiosidad", "No vas a creer lo que encontré en {the}"),
    ("Curiosidad", "El secreto de {the} que nadie te contó"),
    ("Curiosidad", "{topic}: la verdad que nadie quería contar"),
    ("Curiosidad", "Nadie esperaba lo que salió en {the} de {money}"),
    ("Curiosidad", "Esto es lo que sale en {the} de {money}"),
    # Reto/Experimento
    ("Reto/Experimento", "{verb} {the} {dur_phrase} y esto fue lo que pasó"),
    ("Reto/Experimento", "{verb} {the} y el resultado me sorprendió"),
    ("Reto/Experimento", "{verb} {the} de {money} y esto fue lo que salió"),
    ("Reto/Experimento", "Usé {the} durante {dur}: esto pasó"),
    ("Reto/Experimento", "{dur} con {the}: el experimento completo"),
    ("Reto/Experimento", "Hice un experimento con {the} y pasó esto"),
    ("Reto/Experimento", "Reto extremo con {the}: ¿lo logré?"),
    ("Reto/Experimento", "Así fue mi experiencia con {the}"),
    ("Reto/Experimento", "{verb} {the} como nunca antes: te lo cuento"),
    # Dinero
    ("Dinero", "¿Vale la pena gastar {money} en {the}?"),
    ("Dinero", "Gasté {money} en {the} y esto pasó"),
    ("Dinero", "Esto es lo que recibes por {money} en {the}"),
    ("Dinero", "{money} en {the}: ¿buen negocio o estafa?"),
    ("Dinero", "Pagué {money} por {the}: ¿me estafaron?"),
    ("Dinero", "¿{the} de {money} merece la pena?"),
    ("Dinero", "¿Cuánto vale realmente {the}?"),
    ("Dinero", "¿Vale la pena pagar por {the}?"),
    ("Dinero", "{money} bien gastados en {the}: ¿acierto o error?"),
    # Comparación
    ("Comparación", "{vs} en {the}: ¿cuál es mejor?"),
    ("Comparación", "{topic}: {vs}, ¿cuál gana?"),
    ("Comparación", "Comparé {vs} en {the} y el resultado sorprende"),
    ("Comparación", "¿Quién gana? {vs} con {the}"),
    ("Comparación", "De {money_lo} a {money_hi}: ¿qué cambia en {the}?"),
    ("Comparación", "{vs}: la comparación definitiva"),
    ("Comparación", "{topic}: expectativa vs realidad"),
    ("Comparación", "Antes y después de {the}: ¿cambió algo?"),
    ("Comparación", "Lo bueno y lo malo de {the}"),
    ("Comparación", "{vsx}: ¿cuál es mejor de verdad?"),
    ("Comparación", "{vsx}: no vas a creer cuál ganó"),
    ("Comparación", "{vsx}: la prueba definitiva"),
    ("Reto/Experimento", "Hice la prueba: {vsx}, y esto pasó"),
    ("Pregunta", "{vsx}: ¿vale la pena el cambio?"),
    ("Advertencia", "Antes de elegir, mira esto: {vsx}"),
    ("Reacción", "{vsx}: mi reacción al ver el ganador"),
    ("Lista/Top", "3 diferencias clave en {vsx}"),
    ("Dinero", "{vsx}: ¿cuál da más por tu dinero?"),
    ("Curiosidad", "{vsx}: la diferencia que nadie te cuenta"),
    # Advertencia
    ("Advertencia", "No compres {the} sin ver esto"),
    ("Advertencia", "Antes de comprar {the}, mira esto"),
    ("Advertencia", "El error que cometen todos con {the}"),
    ("Advertencia", "Cuidado con {the}: lo que nadie te advierte"),
    ("Advertencia", "{topic}: no cometas este error"),
    ("Advertencia", "No gastes {money} en {the} hasta ver esto"),
    ("Advertencia", "Esto debes saber antes de comprar {the}"),
    ("Advertencia", "¿Estafa o realidad? {topic}"),
    # Pregunta
    ("Pregunta", "¿Y si {the} no es lo que parece?"),
    ("Pregunta", "¿Por qué nadie habla de {the}?"),
    ("Pregunta", "¿Qué hay dentro de {the}?"),
    ("Pregunta", "¿Qué pasa si usas {the} todos los días?"),
    ("Pregunta", "¿Cuánto cuesta realmente {the}?"),
    ("Pregunta", "{topic}: ¿vale la pena o no?"),
    ("Pregunta", "¿Realmente vale la pena comprar {the}?"),
    # Lista/Top
    ("Lista/Top", "3 cosas que nadie te dice de {the}"),
    ("Lista/Top", "5 errores con {the} que debes evitar"),
    ("Lista/Top", "7 detalles de {the} que casi nadie ve"),
    ("Lista/Top", "Los 3 momentos más locos de {the}"),
    ("Lista/Top", "5 cosas que aprendí con {the}"),
    ("Lista/Top", "Top {n}: lo mejor de {the}"),
    ("Lista/Top", "{n} secretos de {the} que debes conocer"),
    # Reacción
    ("Reacción", "No puedo creer lo que pasó con {the}"),
    ("Reacción", "Me quedé sin palabras con {the}"),
    ("Reacción", "Mi reacción con {the}: no me lo esperaba"),
    ("Reacción", "Reaccioné a {the} y me quedé en shock"),
    ("Reacción", "¡{wow}! Mira lo que pasó con {the}"),
    ("Reacción", "¡{wow}! Esto fue lo que salió en {the}"),
    ("Reacción", "¡{best}! Mira lo que salió en {the}"),
    ("Reacción", "Así conseguí {best} en {the}"),
    ("Reacción", "Esto me dejó en shock: {topic}"),
    # From what the clip says
    ("Reacción", "«{quote}» en {the}"),
    ("Curiosidad", "{topic}: «{quote}»"),
    ("Pregunta", "{topic}: {question}"),
    ("Pregunta", "{question} Lo intenté en {the}"),
    ("Curiosidad", "{name} en {the}: nadie esperaba esto"),
    ("Reacción", "Lo que pasó con {name} en {the}"),
]
_SLOT = re.compile(r"\{(\w+)\}")
_BASE_GAP = {"Curiosidad": 2.5, "Advertencia": 2.2, "Pregunta": 2.0, "Reto/Experimento": 2.0, "Reacción": 1.8,
             "Dinero": 1.8, "Comparación": 1.8, "Lista/Top": 1.2}
_GAP_WORDS = re.compile(r"nadie|secreto|\besto\b|no (te )?(lo )?(esperaba|vas a creer)|verdad|error|sin ver|descubr|"
                        r"encontr|pasó|salió|esconde|estafa|sorprend|shock|cuidado|¿", re.I)


def _slots(a, mode):
    short = mode == "short"
    s = {"topic": a["topic_short"] if short else a["topic"], "the": a["the_short"] if short else a["the"],
         "dur": a["duration"], "dur_phrase": a["duration_phrase"], "verb": a["verb"], "wow": a["wow"],
         "best": a["best"], "n": str(a["top_n"]) if a["top_n"] else None,
         "quote": a["quote"], "question": a["question"], "name": a["name"]}
    ms = sorted(a["money"], key=_money_value)
    if ms:
        s["money"] = ms[-1]
    if len({_money_value(x) for x in ms}) > 1:
        s["money_lo"], s["money_hi"] = ms[0], ms[-1]
    if a["vs"]:
        s["vs"] = f"{a['vs'][0]} vs {a['vs'][1]}"
        if a["versus"]:
            s["vsx"] = s["topic"]
    return s


def _finish(t):
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"\b([Dd])e el\b", lambda m: m.group(1) + "el", t)
    t = re.sub(r"\b([Aa]) el\b", lambda m: m.group(1) + "l", t)
    t = re.sub(r"\s+([,.:;?!])", r"\1", t)
    t = re.sub(r"([.!?:,;…])\1+", r"\1", t)
    t = t.strip(" ,:;")
    m = re.search(r"[^\W\d_]|\d|\$", t)
    first = re.match(r"[\wáéíóúüñ]+", t[m.start():]) if m else None
    if m and first and not re.search(r"[a-záéíóúñ][A-Z]", first.group(0)) and not t[m.start()].isdigit() and t[m.start()] != "$":
        t = t[:m.start()] + t[m.start()].upper() + t[m.start() + 1:]
    return t


def _valid(t, sentences):
    if not MIN_LEN <= len(t) <= MAX_LEN:
        return False
    if "{" in t or "}" in t or re.search(r"\$(?!\s?\d)", t) or "  " in t or ".." in t:
        return False
    if t.count("¿") != t.count("?") or t.count("¡") != t.count("!") or re.search(r"\b(\w+) \1\b", t, re.I):
        return False
    n = _norm(t)
    return not any(n == _norm(s) or (len(s.split()) >= 4 and _norm(s) in n) for s in sentences)


def _score(t, typ, used):
    spec = 0.0
    spec += 3 if "money" in used or "money_hi" in used else 0
    spec += 3 if "vs" in used else 0
    spec += 2 if used & {"dur", "dur_phrase"} else 0
    spec += 1 if "best" in used else 0
    spec += 1.5 if "wow" in used else 0
    spec += 1 if re.search(r"\d", t) else 0
    spec += 1 if used & {"topic", "the"} else 0
    spec += 2.5 if used & {"quote", "question", "name"} else 0
    gap = _BASE_GAP[typ] + 0.6 * min(3, len(_GAP_WORDS.findall(t)))
    n = len(t)
    ln = 1.0 if 40 <= n <= 60 else 0.6 + 0.4 * (n - 30) / 10 if n < 40 else 1 - 0.4 * (n - 60) / 10
    return round(100 * (0.4 * min(1, spec / 6) + 0.35 * min(1, gap / 4) + 0.25 * max(0, ln)))


def _candidates(a, text):
    sents = _sentences(text)
    out = {}
    for typ, tpl in FORMULAS:
        need = set(_SLOT.findall(tpl))
        best = None
        for mode in ("full", "short"):
            s = _slots(a, mode)
            if any(not s.get(k) for k in need):
                continue
            if a["versus"] and "vs" in need and need & {"topic", "the"}:
                continue  # the topic already is the comparison
            if (a["personal"] or a["spoken"]) and "money" not in need and re.search(r"compr|pag|gast|cuest|vale|estafa|usas|\bus[ée]\b", tpl, re.I):
                continue  # buying advice makes no sense for "mi primer video" or a gameplay
            t = _finish(tpl.format(**s))
            quoted = {_norm(s[k]) for k in ("quote", "question") if k in need}
            if _valid(t, [x for x in sents if _norm(x) not in quoted]):
                sc = _score(t, typ, need) + (1 if mode == "full" else 0)
                if not best or sc > best[0]:
                    best = (sc, t)
        if best:
            key = _norm(best[1])
            if key not in out or out[key]["score"] < best[0]:
                out[key] = {"text": best[1], "type": typ, "score": min(100, best[0])}
    return list(out.values())


def generate(name, text="", seed=0, limit=PAGE, described=False):
    """Ideas for one page; a different `seed` gives the next batch. Returns {topic, topic_short, ideas, speech}.

    With no speech and a meaningless file name there is nothing to build on, so no ideas are made up."""
    a = analyze(name, text, described)
    speech = bool((text or "").strip())
    if not speech and not a["named"]:
        return {"topic": a["topic"], "topic_short": a["topic_short"], "ideas": [], "speech": False}
    cands = _candidates(a, text)
    by_type = {}
    for c in sorted(cands, key=lambda c: (-c["score"], c["text"])):
        by_type.setdefault(c["type"], []).append(c)
    order = sorted(by_type, key=lambda k: (-by_type[k][0]["score"], k))
    flat = []
    for i in range(max((len(v) for v in by_type.values()), default=0)):
        flat += [by_type[k][i] for k in order if i < len(by_type[k])]
    if not flat:
        return {"topic": a["topic"], "topic_short": a["topic_short"], "ideas": [], "speech": speech}
    start = (seed * limit) % len(flat)
    page = [flat[(start + i) % len(flat)] for i in range(min(limit, len(flat)))]
    page.sort(key=lambda c: (-c["score"], c["text"]))
    return {"topic": a["topic"], "topic_short": a["topic_short"], "ideas": page, "speech": speech}
