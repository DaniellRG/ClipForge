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
    o = ["\\an5", f"\\pos({px},{py})", f"\\fn{t.get('font') or 'Arial'}", f"\\fs{fs}", f"\\1c{_c(t.get('color'))}",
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
    from . import timeline_render                 # imported here: timeline_render imports this module at load time
    spec = timeline_render.motion_spec(c)
    if spec:                                      # keyframes / clip animations replace the text's own entrance preset
        return _motion_events(c, spec, o, content, sx, sy, W, H, s0, e0, style)
    if anim == "pop":
        o.append(f"\\fscx{round(sx * .7)}\\fscy{round(sy * .7)}\\t(0,160,\\fscx{sx}\\fscy{sy})")
    elif anim == "fade":
        o.append("\\fad(250,250)")
    elif anim in _EASED:
        return _eased_events(anim, o, content, fs, sx, sy, px, py, s0, e0, c.get("opacity", 1), style, box, t)
    text = "\\N".join(_esc(line) for line in content.split("\n"))
    return _dialogue(style, s0, e0, o, text)


_MOTION_STEP = 1 / 30          # seconds per linear segment (coarser for very long clips)
_MOTION_MAX_EVENTS = 600


def _motion_events(c, spec, o, content, sx, sy, W, H, s0, e0, style):
    """Keyframes and clip animations of a text clip as a chain of short events. Each event moves (\\move), scales (\\fscx/\\fscy),
    rotates (\\frz) and fades (\\alpha through \\t) linearly from the state at its start to the state at its end; the states come from
    timeline_render.motion_at, the same function the video/image export samples, so both match the preview."""
    from . import timeline_render
    base = [tag for tag in o if not tag.startswith(("\\pos(", "\\frz", "\\alpha&", "\\fscx"))]
    base_scale = max(.001, float(c.get("scale", 1) or 1))
    text = "\\N".join(_esc(line) for line in content.split("\n"))
    step = max(_MOTION_STEP, (e0 - s0) / _MOTION_MAX_EVENTS)
    n = max(1, int(-(-(e0 - s0) // step)))

    def pose(m):
        return (f"\\fscx{round(sx * m['scale'] / base_scale)}\\fscy{round(sy * m['scale'] / base_scale)}"
                f"\\frz{-m['rot']:.1f}{_alpha(m['opacity'], 1)}")

    events = []
    for k in range(n):
        a, b = s0 + k * step, min(s0 + (k + 1) * step, e0)
        if b <= a:
            break
        ma, mb = timeline_render.motion_at(c, a - s0, spec), timeline_render.motion_at(c, b - s0, spec)
        ms = max(1, round((b - a) * 1000))
        (x0, y0), (x1, y1) = (round(W * ma["x"]), round(H * ma["y"])), (round(W * mb["x"]), round(H * mb["y"]))
        tags = base + [f"\\move({x0},{y0},{x1},{y1},0,{ms})" if (x0, y0) != (x1, y1) else f"\\pos({x0},{y0})", pose(ma)]
        if pose(mb) != pose(ma):
            tags.append(f"\\t(0,{ms},{pose(mb)})")
        events.append(_dialogue(style, a, b, tags, text))
    return "\n".join(events)


def _dialogue(style, s0, e0, o, text):
    return f"Dialogue: 1,{_t(s0)},{_t(e0)},{style},,0,0,0,,{{{''.join(o)}}}{text}"


# Entrance animations. Timings and curves mirror static/js/textanim.js (keep both in sync).
_EASED = ("bounce", "slide", "zoom", "blur", "typewriter")
_ENTRANCE_MS = 400
_ACCEL = 0.4          # ease-out exponent (p ** 0.4)
_SLIDE_EM, _ZOOM_FROM, _BLUR_EM = 0.6, 2, 0.12
_BOUNCE_FROM, _BOUNCE_PEAK, _BOUNCE_T1 = 0.5, 1.12, 240
_CHAR_STEP, _TYPE_CAP = 0.05, 1.5
_SLIDE_SEGMENTS = 4


def _alpha(opacity, factor):
    return f"\\alpha&H{int(round((1 - opacity * factor) * 255)):02X}&"


def _eased_events(anim, o, content, fs, sx, sy, px, py, s0, e0, opacity, style, box, t):
    opacity = opacity if opacity < 0.99 else 1
    if anim == "bounce":
        pk, fr = _BOUNCE_PEAK, _BOUNCE_FROM
        o += [f"\\fscx{round(sx * fr)}\\fscy{round(sy * fr)}",
              f"\\t(0,{_BOUNCE_T1},{_ACCEL},\\fscx{round(sx * pk)}\\fscy{round(sy * pk)})",
              f"\\t({_BOUNCE_T1},{_ENTRANCE_MS},{_ACCEL},\\fscx{sx}\\fscy{sy})"]
    elif anim == "zoom":
        o += [f"\\fscx{round(sx * _ZOOM_FROM)}\\fscy{round(sy * _ZOOM_FROM)}{_alpha(opacity, 0)}",
              f"\\t(0,{_ENTRANCE_MS},{_ACCEL},\\fscx{sx}\\fscy{sy}{_alpha(opacity, 1)})"]
    elif anim == "blur":
        o += [f"\\blur{max(1, round(fs * _BLUR_EM))}{_alpha(opacity, 0)}",
              f"\\t(0,{_ENTRANCE_MS},{_ACCEL},\\blur0{_alpha(opacity, 1)})"]
    text = "\\N".join(_esc(line) for line in content.split("\n"))
    if anim == "slide":
        pos = o.pop(1)
        n = _SLIDE_SEGMENTS
        seg_ms = _ENTRANCE_MS // n
        events = []
        for k in range(n):
            a, b = s0 + k * seg_ms / 1000, min(s0 + (k + 1) * seg_ms / 1000, e0)
            if a >= e0:
                break
            f0, f1 = (k / n) ** _ACCEL, ((k + 1) / n) ** _ACCEL
            y0, y1 = py + round(fs * _SLIDE_EM * (1 - f0)), py + round(fs * _SLIDE_EM * (1 - f1))
            seg = o + [f"\\move({px},{y0},{px},{y1},0,{seg_ms})", _alpha(opacity, f0),
                       f"\\t(0,{seg_ms},{_alpha(opacity, f1)})"]
            events.append(_dialogue(style, a, b, seg, text))
        if s0 + _ENTRANCE_MS / 1000 < e0:
            events.append(_dialogue(style, s0 + _ENTRANCE_MS / 1000, e0, o + [pos], text))
        return "\n".join(events)
    if anim == "typewriter":
        lines = content.split("\n")
        n = sum(len(line) for line in lines)
        step = min(_CHAR_STEP, min(_TYPE_CAP, (e0 - s0) / 2) / n) if n else _CHAR_STEP
        shown = _alpha(opacity, 1) + (f"\\3a&H{int((1 - float(t['bgOpacity'])) * 255):02X}&" if box and opacity == 1 else "")
        i, out = 0, []
        for line in lines:
            chars = []
            for ch in line:
                ms = int(round(i * step * 1000))
                chars.append(f"{{\\alpha&HFF&\\t({ms},{ms + 1},{shown})}}{_esc(ch)}")
                i += 1
            out.append("".join(chars))
        text = "\\N".join(out)
    return _dialogue(style, s0, e0, o, text)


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
