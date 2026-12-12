"""Texto y subtítulos de la línea de tiempo → archivo ASS (se quema con FFmpeg/libass)."""
import re

KEYWORDS = {"nunca", "siempre", "error", "errores", "secreto", "gratis", "increíble", "importante", "dinero", "clave",
            "truco", "mejor", "peor", "cuidado", "ojo", "never", "always", "secret", "free", "mistake", "best",
            "worst", "money", "important"}


def _c(hexcol, alpha=0):
    h = (hexcol or "#FFFFFF").lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha:02X}{b}{g}{r}&".upper()


def _t(sec):
    ms = max(0, int(round(sec * 1000)))
    return f"{ms // 3600000}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}.{ms % 1000 // 10:02d}"


def _esc(s):
    return s.replace("\\", "").replace("{", "(").replace("}", ")")


def _is_key(w):
    return bool(re.search(r"\d", w)) or re.sub(r"\W", "", w.lower()) in KEYWORDS or (len(w) > 3 and w.isupper())


def build_ass(proj, W, H, dur):
    cs = proj.get("captionStyle") or {}
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: N,Arial,48,&H00FFFFFF&,&H00FFFFFF&,&H00000000&,&H80000000&,-1,0,0,0,100,100,0,0,1,2,0,5,{int(W * .06)},{int(W * .06)},0,1
Style: B,Arial,48,&H00FFFFFF&,&H00FFFFFF&,&H00000000&,&H80000000&,-1,0,0,0,100,100,0,0,3,10,0,5,{int(W * .06)},{int(W * .06)},0,1

[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""
    tracks = {t["id"]: t for t in proj.get("tracks", [])}
    ev = []
    for c in proj.get("clips", []):
        tr = tracks.get(c.get("track"))
        if not tr or tr.get("hidden"):
            continue
        s0, e0 = c["start"], min(c["start"] + c["dur"], dur)
        if e0 <= s0:
            continue
        px, py = int(W * c.get("x", .5)), int(H * c.get("y", .5))
        if c["type"] == "text":
            ev.append(_text_event(c, W, H, px, py, s0, e0))
        elif c["type"] == "caption":
            ev += _caption_events(c, cs, W, H, px, py, s0, e0)
    ev = [e for e in ev if e]
    return head + "\n".join(ev) + "\n"


def _text_event(c, W, H, px, py, s0, e0):
    t = c.get("text") or {}
    content = t.get("content") or ""
    if not content.strip():
        return ""
    if t.get("upper"):
        content = content.upper()
    fs = max(8, int(H * float(t.get("size", .05)) * float(c.get("scale", 1))))
    outline = max(0, round(fs * float(t.get("strokeW", 0))))
    box = float(t.get("bgOpacity", 0)) > 0.01
    style = "B" if box else "N"
    o = [f"\\an5\\pos({px},{py})", f"\\fn{t.get('font') or 'Arial'}", f"\\fs{fs}", f"\\1c{_c(t.get('color'))}",
         f"\\b{1 if t.get('bold', True) else 0}", f"\\i{1 if t.get('italic') else 0}"]
    if box:
        pad = max(2, int(fs * .22))
        o += [f"\\bord{pad}", f"\\3c{_c(t.get('bg') or '#000000')}", f"\\3a&H{int((1 - float(t['bgOpacity'])) * 255):02X}&", "\\shad0"]
    else:
        o += [f"\\bord{outline}", f"\\3c{_c(t.get('stroke') or '#000000')}",
              f"\\shad{round(fs * float(t.get('shadow', 0)))}"]
    if c.get("rot"):
        o.append(f"\\frz{-float(c['rot']):.1f}")
    if c.get("opacity", 1) < 0.99:
        o.append(f"\\alpha&H{int((1 - c['opacity']) * 255):02X}&")
    anim = t.get("anim", "none")
    sx, sy = round(100 * float(c.get("sx", 1))), round(100 * float(c.get("sy", 1)))
    o.append(f"\\fscx{sx}\\fscy{sy}")
    if anim == "pop":
        o.append(f"\\fscx{round(sx * .7)}\\fscy{round(sy * .7)}\\t(0,160,\\fscx{sx}\\fscy{sy})")
    elif anim == "fade":
        o.append("\\fad(250,250)")
    text = "\\N".join(_esc(line) for line in content.split("\n"))
    return f"Dialogue: 1,{_t(s0)},{_t(e0)},{style},,0,0,0,,{{{''.join(o)}}}{text}"


def _caption_events(c, cs, W, H, px, py, s0, e0):
    words = c.get("caption", {}).get("words") or []
    if not words:
        return []
    st = {**cs, **(c.get("style") or {})}
    base, hl, key = st.get("base", "#FFFFFF"), st.get("hl"), st.get("key")
    upper = bool(st.get("upper"))
    use_hl = bool(st.get("word", True)) and bool(hl)
    use_key = bool(st.get("keywords", True)) and bool(key)
    fs = max(10, int(H * float(st.get("size", .045)) * float(c.get("scale", 1))))
    outline = max(1, round(fs * float(st.get("ow", .08))))
    box = bool(st.get("box"))
    style = "B" if box else "N"
    glow = "\\blur3" if st.get("glow") else ""
    sx, sy = round(100 * float(c.get("sx", 1))), round(100 * float(c.get("sy", 1)))
    pre = (f"\\fscx{sx}\\fscy{sy}\\an5\\pos({px},{py})\\fn{st.get('font') or 'Arial'}\\fs{fs}\\3c{_c(st.get('out', '#000000'))}"
           + (f"\\bord{max(6, int(fs * .2))}\\3a&H40&\\shad0" if box else f"\\bord{outline}\\shad{round(fs * float(st.get('shadow', .03)))}"))
    ws = [[(_esc(w[0]).upper() if upper else _esc(w[0])), s0 + float(w[1]), s0 + float(w[2])] for w in words]
    last_end = min(ws[-1][2] + .12, e0)

    def render(active):
        parts = []
        for j, w in enumerate(ws):
            col = hl if (use_hl and j == active) else (key if (use_key and _is_key(w[0])) else base)
            parts.append(f"{{\\1c{_c(col)}}}{w[0]}")
        return " ".join(parts)
    out = []
    if use_hl:
        for j, w in enumerate(ws):
            s = max(s0, w[1])
            e = ws[j + 1][1] if j + 1 < len(ws) else last_end
            pop = f"\\fscx{round(sx * .85)}\\fscy{round(sy * .85)}\\t(0,110,\\fscx{sx}\\fscy{sy})" if (st.get("anim") and j == 0) else ""
            if e > s:
                out.append(f"Dialogue: 2,{_t(s)},{_t(min(e, e0))},{style},,0,0,0,,{{{pre}{glow}{pop}}}{render(j)}")
    else:
        pop = f"\\fscx{round(sx * .9)}\\fscy{round(sy * .9)}\\t(0,100,\\fscx{sx}\\fscy{sy})" if st.get("anim") else ""
        out.append(f"Dialogue: 2,{_t(s0)},{_t(last_end)},{style},,0,0,0,,{{{pre}{glow}{pop}}}{render(-1)}")
    return out
