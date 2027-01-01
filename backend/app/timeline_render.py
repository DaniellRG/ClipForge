"""Convierte el proyecto (pistas + clips) en un comando FFmpeg y lo renderiza."""
import math, re, shutil
from pathlib import Path
from . import emojis, faces, packs
from .config import TEMP
from . import encoders
from .ffmpeg_utils import run_ffmpeg
from .subs_ass import build_ass

# Blend modes the export understands: the ids are FFmpeg `blend=all_mode` names (the editor preview maps them to CSS in blendmodes.js).
BLEND_MODES = ("screen", "multiply", "overlay", "lighten", "darken", "difference", "addition")
ASPECTS = {"9:16": (9, 16), "16:9": (16, 9), "1:1": (1, 1), "4:5": (4, 5), "3:4": (3, 4)}


def _even(v):
    v = int(round(v))
    return max(2, v - v % 2)


def out_size(aspect, res):
    aw, ah = ASPECTS.get(aspect, (9, 16))
    S = int(res) if str(res).isdigit() else 1080
    if aw < ah:
        return _even(S), _even(S * ah / aw)
    if aw > ah:
        return _even(S * aw / ah), _even(S)
    return _even(S), _even(S)


def project_duration(proj):
    return max([c["start"] + c["dur"] for c in proj.get("clips", [])] + [0.5])


def _col(h):
    """Hex colour for FFmpeg filters; anything else falls back to black so project data cannot inject filter syntax."""
    h = str(h or "#000000").lstrip("#")
    return "0x" + (h if re.fullmatch(r"[0-9a-fA-F]{6}", h) else "000000")


# ---- shapes with a "kind": a single RGBA frame masked with geq, rotated, looped for the clip's duration and overlaid ----
SHAPE_ROUND = {"rounded": .25, "pill": .5}
_STAR_RI = .381966
_STAR_X = math.sin(math.radians(72))
_STAR_H = 1 + math.cos(math.radians(36))
_STAR_A = (_STAR_RI * math.cos(math.radians(36)), _STAR_RI * math.sin(math.radians(36)))
_HEART_D = math.sqrt(.5)
_HEART_X = .5 + _HEART_D / 2
_HEART_H = _HEART_X + _HEART_D


def _stroke_px(stroke, bw, bh):
    try:
        v = float(stroke)
    except (TypeError, ValueError):
        v = 0.0
    v = min(.5, max(.02, v or .12))
    return max(1, int(round(v * min(bw, bh))))


def _shape_alpha(kind, bw, bh, stroke=None):
    """FFmpeg geq expression (0/1) for the shape's coverage at pixel (X,Y), or None for a plain rectangle."""
    if not isinstance(kind, str):
        return None
    fx, fy = f"((X+0.5)/{bw})", f"((Y+0.5)/{bh})"
    u, v = f"(2*{fx}-1)", f"(2*{fy}-1)"
    if kind in SHAPE_ROUND:
        r = SHAPE_ROUND[kind] * min(bw, bh)
        return (f"lt(pow(max(abs(X+0.5-{bw / 2:.4f})-{bw / 2 - r:.4f},0),2)+pow(max(abs(Y+0.5-{bh / 2:.4f})-{bh / 2 - r:.4f},0),2),{r * r:.4f})")
    if kind == "ellipse":
        return f"lt(pow({u},2)+pow({v},2),1)"
    if kind in ("ring", "outline"):
        sp = _stroke_px(stroke, bw, bh)
        ax, ay = max(.02, 1 - 2 * sp / bw), max(.02, 1 - 2 * sp / bh)
        if kind == "ring":
            return f"lt(pow({u},2)+pow({v},2),1)*gte(pow({u}/{ax:.6f},2)+pow({v}/{ay:.6f},2),1)"
        return f"1-lt(abs({u}),{ax:.6f})*lt(abs({v}),{ay:.6f})"
    if kind == "triangle":
        return f"lt(abs({u}),{fy})"
    if kind == "diamond":
        return f"lt(abs({u})+abs({v}),1)"
    if kind == "star":
        px, py = f"({u}*{_STAR_X:.6f})", f"(-1+{fy}*{_STAR_H:.6f})"
        psi = f"mod(atan2(abs({px}),-{py}),{2 * math.pi / 5:.6f})"
        phi = f"min({psi},{2 * math.pi / 5:.6f}-{psi})"
        nx, ny = _STAR_A[1], 1 - _STAR_A[0]          # outward normal of the edge between an outer and an inner vertex (folded sector)
        return f"lt(hypot({px},{py})*({nx:.6f}*cos({phi})+{ny:.6f}*sin({phi})),{nx:.6f})"
    if kind == "heart":
        hx, hy = f"(({fx}-0.5)*{2 * _HEART_X:.6f})", f"({fy}*{_HEART_H:.6f}-{_HEART_X:.6f})"
        c = _HEART_D / 2
        return (f"gt(lt(abs({hx})+abs({hy}),{_HEART_D:.6f})+lt(pow({hx}+{c:.6f},2)+pow({hy}+{c:.6f},2),.25)"
                f"+lt(pow({hx}-{c:.6f},2)+pow({hy}+{c:.6f},2),.25),0)")
    if kind == "arrow":
        return f"gt(lt({fx},.6)*lt(abs({fy}-.5),.15)+gte({fx},.6)*lt(abs({fy}-.5),.5*(1-{fx})/.4),0)"
    if kind == "bubble":
        body_h = .8 * bh
        r = .25 * min(bw, body_h)
        body = (f"lt(pow(max(abs(X+0.5-{bw / 2:.4f})-{bw / 2 - r:.4f},0),2)+pow(max(abs(Y+0.5-{body_h / 2:.4f})-{body_h / 2 - r:.4f},0),2),{r * r:.4f})"
                f"*lt(Y+0.5,{body_h:.4f})")
        t = f"(({fy}-.78)/.22)"
        tail = f"gte({fy},.8)*gt({fx},.15-.03*{t})*lt({fx},.35-.23*{t})"
        return f"gt({body}+{tail},0)"
    return None


def _shape_source(sh, alpha, bw, bh, fps, c, s0, dur, label):
    """One-frame RGBA source with the shape's mask, rotated, looped to the clip's length and shifted to its start time."""
    col = _col(sh.get("color", "#ffffff"))[2:]
    r, g, b = (int(col[i:i + 2], 16) for i in (0, 2, 4))
    f = [f"color=c={_col(sh.get('color', '#ffffff'))}:s={bw}x{bh}:r={fps}:d=0.001", "format=rgba",
         f"geq=r={r}:g={g}:b={b}:a='255*({alpha})'"]
    try:
        rot = float(c.get("rot") or 0)
    except (TypeError, ValueError):
        rot = 0.0
    if rot % 360:
        a = f"{math.radians(rot):.6f}"
        f.append(f"rotate=a={a}:c=none:ow='rotw({a})':oh='roth({a})'")
    try:
        op = min(1.0, max(0.0, float(c.get("opacity", 1))))
    except (TypeError, ValueError):
        op = 1.0
    if op < 1:
        f.append(f"colorchannelmixer=aa={op:.2f}")
    f += ["loop=loop=-1:size=1:start=0", f"trim=duration={dur:.3f}", f"setpts=PTS-STARTPTS+{s0:.3f}/TB"]
    return ",".join(f) + f"[{label}]"


def _atempo(sp):
    chain = []
    while sp > 2.0:
        chain.append("atempo=2.0"); sp /= 2.0
    while sp < 0.5:
        chain.append("atempo=0.5"); sp /= 0.5
    chain.append(f"atempo={sp:.4f}")
    return ",".join(chain)


# ---- speed ramps (S5): the maths mirrors backend/app/static/js/speedramp.js; backend/tests/snapshots/speed_ramp_vectors.json keeps them equal ----
RAMP_MIN, RAMP_MAX, RAMP_POINTS_MAX = 0.1, 10.0, 6
RAMP_MAX_SEGMENTS = 400          # a very long ramp is cut into coarser pieces than 0.1 s so the filter graph stays a sane size
_RAMP_EPS = 1e-9


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def ramp_points(raw):
    """Valid curve points: 2-6 pairs [u, speed], u clamped to 0..1 and increasing (a repeated u keeps the first), speed clamped to 0.1-10. None when unusable."""
    if not isinstance(raw, (list, tuple)) or not 2 <= len(raw) <= RAMP_POINTS_MAX:
        return None
    pts = []
    for p in raw:
        if not isinstance(p, (list, tuple)) or len(p) < 2 or not _is_number(p[0]) or not _is_number(p[1]):
            return None
        pts.append([min(1, max(0, p[0])), min(RAMP_MAX, max(RAMP_MIN, p[1]))])
    pts.sort(key=lambda p: p[0])
    out = []
    for p in pts:
        if not out or p[0] > out[-1][0] + _RAMP_EPS:
            out.append(p)
    return out if len(out) >= 2 else None


def ramp_spec(c):
    """(span, points) of a valid c["ramp"] on a video or audio clip, else None (a broken ramp is ignored and the constant speed applies)."""
    r = c.get("ramp")
    if c.get("type") not in ("video", "audio") or not isinstance(r, dict):
        return None
    points, span = ramp_points(r.get("points")), r.get("span")
    if not points or not _is_number(span) or not 0 < span <= 1e5:
        return None
    return float(span), points


def _ramp_closed(points):
    pts = [[p[0], p[1]] for p in points]
    if pts[0][0] > 0:
        pts.insert(0, [0, pts[0][1]])
    if pts[-1][0] < 1:
        pts.append([1, pts[-1][1]])
    return pts


def _ramp_inverse_integral(pts, u):
    acc = 0.0
    for i in range(1, len(pts)):
        (ua, sa), (ub, sb) = pts[i - 1], pts[i]
        if u <= ua:
            break
        hi = min(u, ub)
        sh = sa + (sb - sa) * (hi - ua) / (ub - ua)
        acc += (hi - ua) / sa if abs(sb - sa) < 1e-12 else math.log(sh / sa) * (ub - ua) / (sb - sa)
    return acc


def ramp_duration(span, points):
    """Timeline seconds the source range `span` takes under the curve (integral of 1/speed)."""
    return span * _ramp_inverse_integral(_ramp_closed(points), 1)


def ramp_source_at(t, span, points):
    """Source seconds from the start of the range reached `t` timeline seconds into the clip."""
    pts = _ramp_closed(points)
    total = span * _ramp_inverse_integral(pts, 1)
    if not t > 0:
        return 0.0
    if t >= total:
        return float(span)
    lo, hi = 0.0, 1.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if span * _ramp_inverse_integral(pts, mid) < t:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2 * span


def ramp_speed_at(t, span, points):
    pts = _ramp_closed(points)
    u = ramp_source_at(t, span, points) / span if span > 0 else 0
    if u <= pts[0][0]:
        return pts[0][1]
    for i in range(1, len(pts)):
        if u <= pts[i][0]:
            (ua, sa), (ub, sb) = pts[i - 1], pts[i]
            return sa + (sb - sa) * (u - ua) / (ub - ua)
    return pts[-1][1]


def ramp_segments(span, points, max_out=0.1):
    """Constant-speed pieces covering the range, each at most `max_out` output seconds: [{src0, src1, out0, out1, speed}]."""
    if not span > 0:
        return []
    total = ramp_duration(span, points)
    n = max(1, math.ceil(total / max_out - 1e-9))
    out, prev_src, prev_out = [], 0.0, 0.0
    for i in range(1, n + 1):
        o = total if i == n else total * i / n
        src = float(span) if i == n else ramp_source_at(o, span, points)
        out.append({"src0": prev_src, "src1": src, "out0": prev_out, "out1": o, "speed": (src - prev_src) / (o - prev_out)})
        prev_src, prev_out = src, o
    return out


def ramp_export_max_out(total):
    """Longest output piece for the export: 0.1 s, or coarser when the ramp would need more than RAMP_MAX_SEGMENTS pieces."""
    return max(0.1, total / RAMP_MAX_SEGMENTS)


def _ramp_setpts(segs):
    """setpts filter that maps source time to output time through the segments: one flat sum, out(T) = T/s0 + sum(max(0, T-a_i) * (1/s_i - 1/s_(i-1)))."""
    terms = [f"ld(0)/{segs[0]['speed']:.9f}"]
    for prev, seg in zip(segs, segs[1:]):
        k = 1 / seg["speed"] - 1 / prev["speed"]
        if abs(k) > 1e-9:
            terms.append(f"max(0,ld(0)-{seg['src0']:.6f})*{k:.9f}")
    return "setpts='st(0,(PTS-STARTPTS)*TB);(" + "+".join(terms) + ")/TB'"


def _volume_expr(keys, dur):
    points = []
    for key in keys or []:
        try:
            t, value = float(key[0]), float(key[1])
        except (TypeError, ValueError, IndexError):
            continue
        if math.isfinite(t) and math.isfinite(value):
            points.append((max(0.0, min(float(dur), t)), max(0.0, min(2.0, value))))
    points.sort(key=lambda p: p[0])
    deduped = []
    for point in points:
        if deduped and abs(point[0] - deduped[-1][0]) < .001:
            deduped[-1] = point
        else:
            deduped.append(point)
    if not deduped:
        return None
    if deduped[0][0] > 0:
        deduped.insert(0, (0.0, deduped[0][1]))
    if deduped[-1][0] < dur:
        deduped.append((float(dur), deduped[-1][1]))
    expression = f"{deduped[-1][1]:.4f}"
    for (ta, va), (tb, vb) in reversed(list(zip(deduped, deduped[1:]))):
        if tb - ta < .001:
            continue
        linear = f"{va:.4f}+({vb - va:.4f})*(t-{ta:.4f})/{tb - ta:.4f}"
        expression = f"if(lt(t\\,{tb:.4f})\\,{linear}\\,{expression})"
    return expression


# ---- Motion: keyframes (c["kf"]) and clip animations (c["anim"]) ----
# ease / value_at / anim_offsets / motion_at mirror static/js/keyframes.js and static/js/clipanim.js. Both sides are pinned by
# tests/snapshots/keyframe_vectors.json. Project data comes from the client: anything invalid is ignored or clamped, never trusted.
KEY_PROPS = ("x", "y", "scale", "rot", "opacity")
KEY_EASES = ("linear", "smooth", "in", "out")
KEY_RANGES = {"x": (-3.0, 4.0), "y": (-3.0, 4.0), "scale": (0.01, 10.0), "rot": (-3600.0, 3600.0), "opacity": (0.0, 1.0)}
KEY_MAX = 500
ANIM_IN_TYPES = ("fade", "zoomin", "zoomout", "left", "right", "up", "down", "pop")
ANIM_LOOP_TYPES = ("pulse", "shake", "sway", "float")
ANIM_DUR_DEFAULT, ANIM_DUR_MIN, ANIM_DUR_MAX = 0.5, 0.1, 3.0
ANIM_SPEED_DEFAULT, ANIM_SPEED_MIN, ANIM_SPEED_MAX = 1.0, 0.25, 4.0
_TOLERANCE = {"x": 2e-4, "y": 2e-4, "scale": 1e-3, "rot": 0.02}     # how far the pruned expression may drift from the per-frame value


def _num(v, default=None):
    """A finite float, or `default` (booleans and non-numbers are rejected)."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return default
    return float(v)


def ease(kind, p):
    p = min(1.0, max(0.0, p))
    if kind == "smooth":
        return p * p * (3 - 2 * p)
    if kind == "in":
        return p * p
    if kind == "out":
        return p * (2 - p)
    return p


def value_at(keys, t, fallback=0.0):
    """Value of a sorted [[t, v, ease], ...] list at `t` (the ease of a key shapes the segment that starts at it)."""
    if not keys:
        return fallback
    if t <= keys[0][0]:
        return keys[0][1]
    if t >= keys[-1][0]:
        return keys[-1][1]
    i = 1
    while keys[i][0] < t:
        i += 1
    (ta, va), (tb, vb), kind = keys[i - 1][:2], keys[i][:2], (keys[i - 1][2] if len(keys[i - 1]) > 2 else "linear")
    return va + (vb - va) * ease(kind, (t - ta) / (tb - ta))


def _clean_keys(raw, prop, dur):
    """Sorted, de-duplicated [[t, v, ease], ...] with finite numbers clamped to the property's range; invalid entries are dropped."""
    if not isinstance(raw, (list, tuple)):
        return []
    lo, hi = KEY_RANGES[prop]
    points = []
    for key in raw[:KEY_MAX]:
        if not isinstance(key, (list, tuple)) or len(key) < 2:
            continue
        t, v = _num(key[0]), _num(key[1])
        if t is None or v is None:
            continue
        kind = key[2] if len(key) > 2 and isinstance(key[2], str) and key[2] in KEY_EASES else "linear"
        points.append((max(0.0, min(float(dur), t)), min(hi, max(lo, v)), kind))
    points.sort(key=lambda k: k[0])
    out = []
    for point in points:
        if out and abs(point[0] - out[-1][0]) < 1e-3:
            out[-1] = point
        else:
            out.append(point)
    return [list(k) for k in out]


def anim_dur(value, clip_dur):
    """Entrance/exit length: within [0.1, 3] s and never more than half of the clip."""
    return min(min(ANIM_DUR_MAX, max(ANIM_DUR_MIN, _num(value, ANIM_DUR_DEFAULT))), max(0.0, clip_dur) / 2)


def loop_speed(value):
    return min(ANIM_SPEED_MAX, max(ANIM_SPEED_MIN, _num(value, ANIM_SPEED_DEFAULT)))


def _anim_spec(raw):
    """Only the valid slots of c["anim"]: {"in": (type, dur), "out": (type, dur), "loop": (type, speed)}, or None."""
    if not isinstance(raw, dict):
        return None
    spec = {}
    for slot, types in (("in", ANIM_IN_TYPES), ("out", ANIM_IN_TYPES), ("loop", ANIM_LOOP_TYPES)):
        item = raw.get(slot)
        if isinstance(item, dict) and isinstance(item.get("type"), str) and item["type"] in types:
            spec[slot] = (item["type"], item.get("speed") if slot == "loop" else item.get("dur"))
    return spec or None


def _entrance_state(kind, p):
    p = min(1.0, max(0.0, p))
    e = 1 - (1 - p) ** 3
    s = {"dx": 0.0, "dy": 0.0, "scale": 1.0, "rot": 0.0, "opacity": 1.0}
    if kind == "fade":
        s["opacity"] = e
    elif kind == "zoomin":
        s["scale"], s["opacity"] = .5 + .5 * e, e
    elif kind == "zoomout":
        s["scale"], s["opacity"] = 1.5 - .5 * e, e
    elif kind == "left":
        s["dx"] = e - 1
    elif kind == "right":
        s["dx"] = 1 - e
    elif kind == "up":
        s["dy"] = e - 1
    elif kind == "down":
        s["dy"] = 1 - e
    elif kind == "pop":
        q = (p - .6) / .4
        s["scale"] = 1.15 * (1 - (1 - p / .6) ** 3) if p < .6 else 1 + .15 * (1 - q * q * (3 - 2 * q))
        s["opacity"] = min(1.0, p / .2)
    return s


def _loop_state(kind, rel, speed):
    s = {"dx": 0.0, "dy": 0.0, "scale": 1.0, "rot": 0.0, "opacity": 1.0}
    ph = 2 * math.pi * loop_speed(speed) * rel
    if kind == "pulse":
        s["scale"] = 1 + .06 * math.sin(ph)
    elif kind == "shake":
        s["dx"], s["dy"] = .012 * math.sin(ph * 7), .008 * math.sin(ph * 5 + 1.3)
    elif kind == "sway":
        s["rot"] = 5 * math.sin(ph)
    elif kind == "float":
        s["dy"] = .02 * math.sin(ph)
    return s


def anim_offsets(anim, rel, dur):
    """Offsets of a clip animation at clip-local time `rel`: dx/dy in frame fractions, scale and opacity multipliers, rot in degrees."""
    o = {"dx": 0.0, "dy": 0.0, "scale": 1.0, "rot": 0.0, "opacity": 1.0}
    spec = anim if isinstance(anim, dict) and all(isinstance(v, tuple) for v in anim.values()) else _anim_spec(anim)
    if not spec:
        return o

    def add(s):
        o["dx"] += s["dx"]; o["dy"] += s["dy"]; o["scale"] *= s["scale"]; o["rot"] += s["rot"]; o["opacity"] *= s["opacity"]

    if "in" in spec:
        d = anim_dur(spec["in"][1], dur)
        if d > 0 and rel < d:
            add(_entrance_state(spec["in"][0], rel / d))
    if "out" in spec:
        d, left = anim_dur(spec["out"][1], dur), dur - rel
        if d > 0 and left < d:
            add(_entrance_state(spec["out"][0], max(0.0, left) / d))
    if "loop" in spec:
        add(_loop_state(spec["loop"][0], rel, spec["loop"][1]))
    return o


def motion_spec(c):
    """Validated motion of a clip: {"kf": {prop: keys}, "anim": spec-or-None}, or None when it has neither keys nor animation."""
    dur = _num(c.get("dur"), 0.0)
    kf = c.get("kf")
    keys = {}
    if isinstance(kf, dict):
        for prop in KEY_PROPS:
            cleaned = _clean_keys(kf.get(prop), prop, dur)
            if cleaned:
                keys[prop] = cleaned
    anim = _anim_spec(c.get("anim"))
    return {"kf": keys, "anim": anim} if keys or anim else None


def motion_at(c, rel, spec=None):
    """x, y, scale, rot, opacity of clip `c` at clip-local time `rel`: keyed properties replace the static field, the animation adds on top."""
    spec = spec or motion_spec(c) or {"kf": {}, "anim": None}
    dur = _num(c.get("dur"), 0.0)
    rel = min(max(rel, 0.0), dur)
    kf = spec["kf"]
    m = {"x": value_at(kf.get("x"), rel, _num(c.get("x"), .5)), "y": value_at(kf.get("y"), rel, _num(c.get("y"), .5)),
         "scale": value_at(kf.get("scale"), rel, _num(c.get("scale"), 1.0)), "rot": value_at(kf.get("rot"), rel, _num(c.get("rot"), 0.0)),
         "opacity": value_at(kf.get("opacity"), rel, _num(c.get("opacity"), 1.0))}
    if spec["anim"]:
        o = anim_offsets(spec["anim"], rel, dur)
        m["x"] += o["dx"]; m["y"] += o["dy"]; m["scale"] *= o["scale"]; m["rot"] += o["rot"]; m["opacity"] *= o["opacity"]
    m["opacity"] = min(1.0, max(0.0, m["opacity"]))
    m["scale"] = max(.01, m["scale"])
    return m


def _simplify(points, tol):
    """Fewest knots of a sampled curve that keep a piecewise-linear fit within `tol` (a swing filter: one pass, no recursion)."""
    n = len(points)
    if n <= 2:
        return list(points)
    keep, a = [points[0]], 0
    while a < n - 1:
        ta, va = points[a]
        lo, hi, last_ok, j = -math.inf, math.inf, a + 1, a + 1
        while j < n:
            t, v = points[j]
            dt = t - ta
            if j == a + 1 or lo <= (v - va) / dt <= hi:
                last_ok = j
            lo, hi = max(lo, (v - tol - va) / dt), min(hi, (v + tol - va) / dt)
            if lo > hi:
                break
            j += 1
        keep.append(points[last_ok])
        a = last_ok
    return keep


def _piecewise_expr(points, offset):
    """FFmpeg expression of the piecewise-linear curve through (t, v) points (t increasing, clip-local), shifted by `offset` seconds.
    The segments sit in a balanced if() tree, so a long curve stays shallow for the expression parser. The time variable is `t`."""
    pts = [(t + offset, v) for t, v in points]
    if len(pts) == 1:
        return f"{pts[0][1]:.6f}"

    def tree(lo, hi):
        if hi - lo == 1:
            (ta, va), (tb, vb) = pts[lo], pts[hi]
            return f"{va:.6f}+({(vb - va) / (tb - ta):.7f})*(t-{ta:.4f})"
        mid = (lo + hi) // 2
        return f"if(lt(t,{pts[mid][0]:.4f}),{tree(lo, mid)},{tree(mid, hi)})"

    return tree(0, len(pts) - 1)


def _motion_plan(c, dur, extra, fps):
    """Per-property motion of a video/image clip sampled at the output frame rate (so it matches the preview frame by frame).

    Returns None without motion. Otherwise {"x"/"y"/"scale"/"rot": [(t, v), ...] pruned knots for the properties that move, and
    "opacity": [(t, v), ...] per-frame steps when opacity moves}. Properties that never leave their static value are absent, so
    the static path of the graph is untouched."""
    spec = motion_spec(c)
    if not spec:
        return None
    frames = int(math.ceil((dur + extra) * fps - 1e-9)) + 1
    times = [k / fps for k in range(frames)]
    samples = [motion_at(c, min(t, dur), spec) for t in times]
    static = {"x": _num(c.get("x"), .5), "y": _num(c.get("y"), .5), "scale": _num(c.get("scale"), 1.0), "rot": _num(c.get("rot"), 0.0),
              "opacity": _num(c.get("opacity"), 1.0)}
    plan = {}
    for prop in KEY_PROPS:
        values = [s[prop] for s in samples]
        keyed = prop in spec["kf"]
        if not keyed and all(abs(v - static[prop]) < 1e-9 for v in values):
            continue
        if prop == "opacity":
            plan[prop] = list(zip(times, values))
        else:
            plan[prop] = _simplify(list(zip(times, values)), _TOLERANCE[prop])
    return plan or None


def _opacity_commands(steps, fps):
    """sendcmd script that sets colorchannelmixer@mo's alpha gain on the first frame at or after each step (only when the value changes)."""
    out, last = [], None
    for t, v in steps:
        v = round(v, 3)
        if v != last:
            out.append(f"{max(0.0, t - 1e-4):.4f} colorchannelmixer@mo aa {v:.3f}")
            last = v
    return ";".join(out), (round(steps[0][1], 3) if steps else 1.0)


def _q(expr):
    """Quote an expression that contains commas (filter option separators)."""
    return f"'{expr}'" if "," in expr else expr


AUDIO_EFFECTS = ("none", "echo", "reverb", "phone", "radio", "deep", "high", "robot")
AUDIO_AMOUNT_DEFAULT = 0.5


def audio_options(c):
    """Validated per-clip audio options (c["audio"]).

    Project data comes from the client, so wrong types, unknown effects and out-of-range numbers are ignored or
    clamped instead of raising. Returns None when the clip has no usable option, so the filter graph stays untouched."""
    raw = c.get("audio")
    if not isinstance(raw, dict):
        return None
    opts = {key: raw.get(key) is True for key in ("pitchWithSpeed", "normalize", "denoise", "voice")}
    effect = raw.get("effect")
    opts["effect"] = effect if isinstance(effect, str) and effect in AUDIO_EFFECTS else "none"
    amount = raw.get("amount")
    ok = isinstance(amount, (int, float)) and not isinstance(amount, bool) and math.isfinite(amount)
    opts["amount"] = min(1.0, max(0.0, float(amount))) if ok else AUDIO_AMOUNT_DEFAULT
    if not (opts["pitchWithSpeed"] or opts["normalize"] or opts["denoise"] or opts["voice"] or opts["effect"] != "none"):
        return None
    return opts


def _pitch_shift(ratio):
    """Change the pitch by `ratio` and keep the duration (resample, then undo the speed change with atempo)."""
    return ["aresample=48000", f"asetrate={48000 * ratio:.1f}", "aresample=48000", _atempo(1 / ratio)]


def _effect_chain(effect, amount):
    a = amount
    if effect == "echo":
        return [f"aecho=0.8:0.88:{int(180 + 320 * a)}:{0.2 + 0.5 * a:.3f}"]
    if effect == "reverb":
        decays = "|".join(f"{d * (0.4 + 1.2 * a):.3f}" for d in (0.4, 0.35, 0.28, 0.2, 0.14))
        return [f"aecho=0.8:0.85:23|41|67|103|151:{decays}"]
    if effect == "phone":
        return ["highpass=f=300", "lowpass=f=3400"]
    if effect == "radio":
        return ["highpass=f=450", "lowpass=f=4200", "acompressor=threshold=0.1:ratio=6:attack=5:release=60:makeup=2",
                f"volume={2 + 6 * a:.1f}dB", "asoftclip=type=tanh", f"volume={-(2 + 6 * a):.1f}dB"]
    if effect == "deep":
        return _pitch_shift(1 - 0.3 * a)
    if effect == "high":
        return _pitch_shift(1 + 0.5 * a)
    if effect == "robot":
        return ["afftfilt=real='hypot(re,im)*cos(0)':imag='hypot(re,im)*sin(0)':win_size=512:overlap=0.75"]
    return []


def _treatment_chain(opts):
    """Treatments first (cleanup), then the creative effect, loudness last."""
    chain = []
    if opts["denoise"]:
        chain.append("afftdn=nf=-25")
    if opts["voice"]:
        chain += ["highpass=f=80", "equalizer=f=3000:t=q:w=1:g=3", "acompressor=threshold=0.125:ratio=3:attack=20:release=250:makeup=1.5"]
    chain += _effect_chain(opts["effect"], opts["amount"])
    if opts["normalize"]:
        chain.append("loudnorm=I=-14:TP=-1.5:LRA=11")
    return chain


TRANSITION_TYPES = ("fade", "black", "slide", "wipe", "zoom",
                    "slideright", "slideup", "slidedown", "push", "flash", "zoomout", "twirl", "blur", "pixelize", "glitch",
                    "wipev", "wipel", "wipediag", "iris")
# These run per-frame filters (geq alpha masks, zoom, rotation) on the first T seconds of the incoming clip only.
SPECIAL_TRANSITIONS = ("wipe", "zoom", "wipev", "wipel", "wipediag", "iris", "zoomout", "twirl")
TRANSITION_DEFAULT, TRANSITION_MIN, TRANSITION_MAX = 0.5, 0.2, 2.0


def _track_transitions(clips, fps):
    """Pair each clip with a valid incoming transition (clip["transIn"]) to the clip right before it.

    Returns (incoming, outgoing): incoming maps clip id -> (type, dur); outgoing maps the previous clip id -> (type, dur).
    Project data comes from the client, so anything invalid is ignored or clamped instead of raising."""
    incoming, outgoing = {}, {}
    tol = 1.0 / max(1, fps) + 1e-3
    media = [c for c in clips if c.get("type") in ("video", "image")]
    for prev, cur in zip(media, media[1:]):
        spec = cur.get("transIn")
        if not isinstance(spec, dict) or spec.get("type") not in TRANSITION_TYPES:
            continue
        try:
            if abs(prev["start"] + prev["dur"] - cur["start"]) > tol:
                continue
            dur = spec.get("dur", TRANSITION_DEFAULT)
            dur = TRANSITION_DEFAULT if isinstance(dur, bool) or not isinstance(dur, (int, float)) or not math.isfinite(dur) else float(dur)
            dur = min(max(dur, TRANSITION_MIN), TRANSITION_MAX, float(prev["dur"]) / 2, float(cur["dur"]) / 2)
        except (KeyError, TypeError, ValueError):
            continue
        if dur < 0.05 or not cur.get("id") or not prev.get("id"):
            continue
        incoming[cur["id"]] = (spec["type"], dur)
        outgoing[prev["id"]] = (spec["type"], dur)
    return incoming, outgoing


def _stepped(fmt, values, t0, t1, hold_end=False):
    """One filter per value, each enabled in its own equal slice of [t0, t1); the last one stays on after t1 when hold_end."""
    n = len(values)
    out = []
    for i, v in enumerate(values):
        a, b = t0 + (t1 - t0) * i / n, t0 + (t1 - t0) * (i + 1) / n
        en = f"gte(t,{a:.3f})" if hold_end and i == n - 1 else f"gte(t,{a:.3f})*lt(t,{b:.3f})"
        out.append(f"{fmt(v)}:enable='{en}'")
    return out


def _transition_out_filters(typ, dur, T, W, H):
    """Extra filters for the outgoing clip (clip-local time; its transition starts at `dur`). Only the types that are not overlay moves."""
    if typ == "flash":
        return [f"fade=t=out:st={dur:.3f}:d={T / 2:.3f}:color=white"]
    if typ == "blur":
        return _stepped(lambda v: f"gblur=sigma={v * H:.2f}:steps=2", (.008, .02, .04), dur, dur + T, True)
    if typ == "pixelize":
        return _stepped(lambda v: f"pixelize=w={v}:h={v}", [max(2, int(W * f)) for f in (.012, .03, .07)], dur, dur + T / 2, True)
    if typ == "glitch":
        s = max(4, int(W * .05))
        return [f"rgbashift=rh=-{s}:bh={s}:enable='between(t,{dur:.3f},{dur + T / 2:.3f})*gt(sin(t*70),-0.3)'", "format=yuva420p"]
    return []


def _transition_in_filters(typ, T, W, H):
    """Extra filters for the incoming clip (clip-local time, the transition covers [0, T])."""
    half = f"fade=t=in:st={T / 2:.3f}:d=0.001:alpha=1"      # hard alpha step at the middle
    if typ == "flash":
        return [half, f"fade=t=in:st={T / 2:.3f}:d={T / 2:.3f}:color=white"]
    if typ == "blur":
        return _stepped(lambda v: f"gblur=sigma={v * H:.2f}:steps=2", (.04, .02, .008), 0.0, T) + [f"fade=t=in:st=0:d={T:.3f}:alpha=1"]
    if typ == "pixelize":
        return [half] + _stepped(lambda v: f"pixelize=w={v}:h={v}", [max(2, int(W * f)) for f in (.07, .03, .012)], T / 2, T)
    if typ == "glitch":
        s = max(4, int(W * .05))
        return [half, f"rgbashift=rh={s}:bh=-{s}:enable='between(t,{T / 2:.3f},{T:.3f})*gt(sin(t*70),-0.3)'", "format=yuva420p"]
    return []


def _special_head(typ, T):
    """The per-frame filter chain that shapes the first T seconds of an incoming clip for the SPECIAL_TRANSITIONS."""
    geq = "geq=lum='lum(X,Y)':cb='cb(X,Y)':cr='cr(X,Y)':a='%s'"
    if typ == "wipe":
        return geq % f"if(lt(X/W,T/{T:.3f}),alpha(X,Y),0)"
    if typ == "wipev":
        return geq % f"if(lt(Y/H,T/{T:.3f}),alpha(X,Y),0)"
    if typ == "wipel":
        return geq % f"if(gt(X/W,1-T/{T:.3f}),alpha(X,Y),0)"
    if typ == "wipediag":
        return geq % f"if(lt((X/W+Y/H)/2,T/{T:.3f}),alpha(X,Y),0)"
    if typ == "iris":
        return geq % f"if(lt(hypot(X-W/2,Y-H/2),T/{T:.3f}*hypot(W/2,H/2)),alpha(X,Y),0)"
    if typ == "zoomout":
        zs = f"(.7+.3*min(1,t/{T:.3f}))"
        return f"fade=t=in:st=0:d={T:.3f}:alpha=1,scale=w='trunc(iw*{zs}/2)*2':h='trunc(ih*{zs}/2)*2':eval=frame"
    if typ == "twirl":
        side = "'ceil(hypot(iw,ih)/2)*2'"
        return f"fade=t=in:st=0:d={T:.3f}:alpha=1,rotate=a='(PI/2)*(1-min(1,t/{T:.3f}))':c=none:ow={side}:oh={side}"
    zs = f"(1+.3*(1-min(1,t/{T:.3f})))"                                    # zoom
    return f"fade=t=in:st=0:d={T:.3f}:alpha=1,scale=w='trunc(iw*{zs}/2)*2':h='trunc(ih*{zs}/2)*2':eval=frame"


# ---- clip effects (clip["vfx"] = {type, amount}) ----
VFX_TYPES = ("shake", "pulse", "zoomin", "zoomout", "sway", "glitch", "pixelate", "mirror", "blurpulse", "chroma", "invert",
             "flash", "leak", "breathe", "dream", "strobe", "vhs", "grain", "oldfilm", "vpulse", "bwflicker")
VFX_DEFAULT_AMOUNT = 0.5
SEPIA = (.393, .769, .189, .349, .686, .168, .272, .534, .131)


def _fnum(v, default):
    """A finite number or `default`; project data comes from the client."""
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else default


def _sepia_mixer(s):
    ident = (1, 0, 0, 0, 1, 0, 0, 0, 1)
    names = ("rr", "rg", "rb", "gr", "gg", "gb", "br", "bg", "bb")
    return "colorchannelmixer=" + ":".join(f"{n}={i * (1 - s) + m * s:.3f}" for n, i, m in zip(names, ident, SEPIA))


def _vfx_spec(c):
    """(type, amount 0-1) of the clip's effect, or None when it has none or it is invalid."""
    spec = c.get("vfx")
    if not isinstance(spec, dict) or not isinstance(spec.get("type"), str) or spec["type"] not in VFX_TYPES:
        return None
    return spec["type"], min(1.0, max(0.0, _fnum(spec.get("amount"), VFX_DEFAULT_AMOUNT)))


def _vfx_parts(typ, a, dur, H):
    """Render recipe of an effect: {pix, zoom, dx, dy}. pix are pixel filters run in the clip chain (clip-local `t`); zoom is a layer
    scale expression and dx/dy an overlay offset in canvas fractions; the latter use @T@ for the clip-local time."""
    pix, zoom, dx, dy = [], None, None, None
    if typ == "shake":
        zoom, dx, dy = f"{1 + .1 * a:.4f}", f"{.03 * a:.4f}*sin(37*@T@)", f"{.02 * a:.4f}*cos(43*@T@)"
    elif typ == "pulse":
        zoom = f"1+{.12 * a:.4f}*pow(sin(PI*1.2*@T@),2)"
    elif typ == "zoomin":
        zoom = f"1+{.3 * a:.4f}*min(1,@T@/{dur:.3f})"
    elif typ == "zoomout":
        zoom = f"1+{.3 * a:.4f}*(1-min(1,@T@/{dur:.3f}))"
    elif typ == "sway":
        zoom, dx = f"{1 + .08 * a:.4f}", f"{.035 * a:.4f}*sin(1.8*@T@)"
    elif typ == "glitch":
        n = int(2 + 18 * a)
        pix = [f"rgbashift=rh=-{n}:bh={n}:enable='gt(sin(t*17)*sin(t*5.3),0.55)'"]
    elif typ == "pixelate":
        n = int(4 + 44 * a)
        pix = [f"pixelize=w={n}:h={n}"]
    elif typ == "mirror":
        m = "if(gt(X,W/2),W-1-X,X)"
        pix = [f"geq=lum='lum({m},Y)':cb='cb({m},Y)':cr='cr({m},Y)':a='alpha({m},Y)'"]
    elif typ == "blurpulse":
        pix = [f"gblur=sigma={H * (.002 + .014 * a):.2f}:enable='lt(mod(t,1.2),0.6)'"]
    elif typ == "chroma":
        n = int(1 + 9 * a)
        pix = [f"rgbashift=rh=-{n}:bh={n}"]
    elif typ == "invert":
        pix = [f"negate=enable='gt(sin(t*9),{.95 - .4 * a:.4f})'"]
    elif typ == "flash":
        pix = [f"eq=brightness='{.9 * a:.4f}*pow(max(0,sin(PI*1.5*t)),16)':eval=frame"]
    elif typ == "leak":
        pix = [f"eq=brightness='{.12 * a:.4f}*(0.5+0.5*sin(2.1*t))':gamma_r='1+{.5 * a:.4f}*(0.5+0.5*sin(1.3*t))'"
               f":gamma_b='1-{.25 * a:.4f}*(0.5+0.5*sin(1.3*t))':eval=frame"]
    elif typ == "breathe":
        pix = [f"eq=brightness='{.08 * a:.4f}*sin(2*t)':contrast='1+{.15 * a:.4f}*sin(2*t)':eval=frame"]
    elif typ == "dream":
        pix = [f"gblur=sigma={H * (.002 + .006 * a):.2f}", f"eq=brightness={.05 * a:.3f}:saturation={1 + .3 * a:.3f}"]
    elif typ == "strobe":
        pix = [f"eq=brightness='lt(mod(t,0.25),0.05)*{.7 * a:.4f}':eval=frame"]
    elif typ == "vhs":
        n = int(1 + 4 * a)
        pix = [f"rgbashift=rh={n}:bh=-{n}", f"noise=alls={int(6 + 20 * a)}:allf=t", f"drawgrid=y=0:h=4:t=1:c=black@{.1 + .25 * a:.2f}",
               "eq=saturation=1.250"]
    elif typ == "grain":
        pix = [f"noise=alls={int(8 + 40 * a)}:allf=t+u"]
    elif typ == "oldfilm":
        pix = [_sepia_mixer(1), f"eq=brightness='{.06 * a:.4f}*(random(1)-0.5)*2':eval=frame", f"noise=alls={int(10 + 20 * a)}:allf=t+u", "vignette=PI/4"]
    elif typ == "vpulse":
        pix = [f"vignette=angle='PI/4-PI/6*{a:.4f}*(0.5+0.5*sin(3*t))':eval=frame"]
    elif typ == "bwflicker":
        pix = [f"hue=s='1-{a:.4f}*lt(mod(t,0.6),0.3)'"]
    return {"pix": pix, "zoom": zoom, "dx": dx, "dy": dy}


def _blend_mode(c):
    """The clip's FFmpeg blend mode, or None for normal/absent/unknown values (those keep the plain overlay path)."""
    mode = c.get("blend")
    return mode if isinstance(mode, str) and mode in BLEND_MODES else None


def _blend_layer(fc, cur, layer, tag, mode, xe, ye, W, H, fps, D, lo, hi, out):
    """Blend `layer` onto the composited `cur` with `mode`; the new base is labelled `out`.
    The layer is first placed on a transparent canvas of the output size. blend() ignores alpha and mixes planes (so both go to RGB first), so the blended frame
    is merged back over the base through the layer's own alpha: outside the clip (in space and time) the base is untouched."""
    fc.append(f"color=c=black@0:s={W}x{H}:r={fps}:d={D:.3f},format=yuva420p[{tag}c]")
    fc.append(f"[{tag}c][{layer}]overlay=x={xe}:y={ye}:eof_action=pass:format=auto[{tag}l]")
    fc.append(f"[{tag}l]split=2[{tag}m][{tag}a]")
    fc.append(f"[{tag}a]alphaextract[{tag}k]")
    fc.append(f"[{cur}]split=2[{tag}b][{tag}u]")
    fc.append(f"[{tag}u]format=gbrp[{tag}g]")        # blend works plane by plane: RGB planes give the same result as the preview's CSS
    fc.append(f"[{tag}m]format=gbrp[{tag}h]")
    fc.append(f"[{tag}g][{tag}h]blend=all_mode={mode}[{tag}x]")
    fc.append(f"[{tag}x][{tag}k]alphamerge,format=yuva420p[{tag}y]")
    fc.append(f"[{tag}b][{tag}y]overlay=eof_action=pass:format=auto:enable='between(t,{lo:.3f},{hi:.3f})'[{out}]")


PREVIEW_MARGIN = 2.0   # seconds around a preview window in which clips are still rendered (audio ducking release, transition tails)


def is_animated_sticker(asset):
    """Animated GIF/WebP imports are stored by ingest as `*_anim_*.webm` (VP9 with alpha)."""
    name = Path(asset.get("path") or "").name
    return "_anim_" in name and name.endswith(".webm")


def is_looping_asset(asset):
    """Assets that repeat for the clip's whole length: animated GIF/WebP imports and overlay-pack loops (`*_loop_*.mp4`)."""
    name = Path(asset.get("path") or "").name
    return is_animated_sticker(asset) or ("_loop_" in name and name.endswith(".mp4"))


def _fonts_option():
    """`:fontsdir='<dir>'` for the ass filter when downloaded font packs are installed, else an empty string."""
    try:
        d = packs.fonts_dir()
        if not d.is_dir() or not any(f.suffix.lower() in (".ttf", ".otf") for f in d.iterdir()):
            return ""
    except OSError:
        return ""
    path = d.as_posix()
    if "'" in path or "\n" in path:
        return ""
    return ":fontsdir='" + path.replace(":", "\\:") + "'"   # inside quotes only the option-level `\:` is needed


def build_command(proj, assets, W, H, fps, window=None):
    """Devuelve (args_ffmpeg_sin_salida, filter_complex_script, warnings, duración).
    window=[start, length] (previews only): clips that cannot show inside the window are left out. Every layer is placed
    by absolute timeline time, so the frames inside the window do not change, and the project duration stays the full one."""
    D = project_duration(proj)
    tracks = proj.get("tracks", [])
    by_track = {t["id"]: t for t in tracks}
    inputs, fc, warns = [], [], []
    n_in = 0
    bg = _col(proj.get("bg", "#000000"))
    fc.append(f"color=c={bg}:s={W}x{H}:r={fps}:d={D:.3f},format=yuv420p[base]")
    cur, seq = "base", 0
    audio_labels = []
    audio_sources = []
    big_upscale = False

    for tr in reversed(tracks):                       # la primera pista de la lista queda arriba
        if tr.get("hidden") and tr["kind"] != "audio":
            continue
        clips = sorted([c for c in proj["clips"] if c["track"] == tr["id"]], key=lambda c: c["start"])
        t_in, t_out = _track_transitions(clips, fps)
        for c in clips:
            typ, s0, dur = c["type"], c["start"], c["dur"]
            e0 = s0 + dur
            if typ == "shape":
                sh = c.get("shape") or {}
                bw, bh = _even(W * float(sh.get("w", .5)) * c.get("scale", 1)), _even(H * float(sh.get("h", .1)) * c.get("scale", 1))
                x, y = int(W * c.get("x", .5) - bw / 2), int(H * c.get("y", .5) - bh / 2)
                seq += 1
                alpha = _shape_alpha(sh.get("kind"), bw, bh, sh.get("stroke"))
                if alpha is None:                     # plain rectangle (also every pre-"kind" project): the original drawbox, unchanged
                    fc.append(f"[{cur}]drawbox=x={x}:y={y}:w={bw}:h={bh}:color={_col(sh.get('color', '#ffffff'))}@{float(c.get('opacity', 1)):.2f}"
                              f":t=fill:enable='between(t,{s0:.3f},{e0:.3f})'[o{seq}]")
                else:
                    fc.append(_shape_source(sh, alpha, bw, bh, fps, c, s0, dur, f"shp{seq}"))
                    fc.append(f"[{cur}][shp{seq}]overlay=x='{W * c.get('x', .5):.2f}-w/2':y='{H * c.get('y', .5):.2f}-h/2':eof_action=pass:format=auto"
                              f":enable='between(t,{s0:.3f},{e0:.3f})'[o{seq}]")
                cur = f"o{seq}"
                continue
            if typ not in ("video", "image", "audio"):
                continue
            if window:
                held = (t_out.get(c.get("id")) or (None, 0.0))[1]
                if e0 + held + PREVIEW_MARGIN < float(window[0]) or s0 - PREVIEW_MARGIN > float(window[0]) + float(window[1]):
                    continue
            a = assets.get(c.get("asset"))
            if not a:
                raise ValueError(f"El medio #{c.get('asset')} de la línea de tiempo ya no está en la biblioteca. Relocalizalo o quitá ese clip antes de exportar.")
            if not Path(a.get("path") or "").is_file():
                raise ValueError(f"El archivo de “{a.get('name') or 'un medio'}” no está disponible. Relocalizalo o quitá ese clip antes de exportar.")
            speed = float(c.get("speed") or 1)
            speed = min(8.0, max(0.1, speed))
            ramp = ramp_spec(c)
            ramp_segs = None
            if ramp:                         # the curve replaces the constant speed: the source range is the ramp's span
                speed = 1.0
                ramp_total = ramp_duration(*ramp)
                ramp_segs = ramp_segments(ramp[0], ramp[1], ramp_export_max_out(ramp_total))
            k = n_in
            out_t = t_out.get(c.get("id")) if typ in ("video", "image") and not tr.get("hidden") else None
            extra = out_t[1] if out_t else 0.0      # the outgoing clip keeps showing while the next one transitions in
            if typ == "image":
                inputs += ["-loop", "1", "-t", f"{dur + extra + .1:.3f}", "-i", a["path"]]
            else:
                src_len = ramp[0] + extra * ramp_segs[-1]["speed"] if ramp else (dur + extra) * speed
                if is_looping_asset(a):  # GIF/WebP imports and overlay loops repeat for the clip's whole length
                    inputs += ["-stream_loop", "-1"]
                    if is_animated_sticker(a):
                        inputs += ["-c:v", "libvpx-vp9"]    # libvpx keeps the alpha of the converted stickers
                inputs += ["-ss", f"{float(c.get('in', 0)):.3f}", "-t", f"{src_len + .1:.3f}", "-i", a["path"]]
            n_in += 1
            # ---- video ----
            if typ in ("video", "image") and not (tr.get("hidden")):
                SW, SH = int(a["width"] or W), int(a["height"] or H)
                fr = c.get("frame") or {}
                FW, FH = _even(W * float(fr.get("w", 1))), _even(H * float(fr.get("h", 1)))
                ch = []
                fit = c.get("fit", "fill")
                keys = c.get("keys")
                if keys and fit == "fill" and typ == "video":
                    cw = _even(min(SW, SH * FW / FH))
                    ch.append(f"crop={cw}:{_even(SH)}:'{faces.x_expr([(max(0.0, kk[0] - float(c.get('in', 0))), kk[1]) for kk in keys], SW, cw)}':0")
                    SW, SH = cw, _even(SH)
                elif c.get("crop"):
                    cr = c["crop"]
                    cw, chh = _even(SW * cr["w"]), _even(SH * cr["h"])
                    cx, cy = int(SW * cr["x"]), int(SH * cr["y"])
                    cx, cy = min(cx, SW - cw), min(cy, SH - chh)
                    ch.append(f"crop={cw}:{chh}:{cx}:{cy}")
                    SW, SH = cw, chh
                ch.append(_ramp_setpts(ramp_segs) if ramp else "setpts=(PTS-STARTPTS)/%s" % f"{speed:.4f}")
                ch.append(f"fps={fps}")
                if fit == "fill":
                    ch += [f"scale={FW}:{FH}:force_original_aspect_ratio=increase:flags=lanczos", f"crop={FW}:{FH}"]
                    eff = max(FW / SW, FH / SH) * float(c.get("scale", 1))
                else:
                    ch.append(f"scale={FW}:{FH}:force_original_aspect_ratio=decrease:flags=lanczos")
                    eff = min(FW / SW, FH / SH) * float(c.get("scale", 1))
                if eff > 1.8:
                    big_upscale = True
                ch.append("setsar=1")
                s = float(c.get("scale", 1))
                in_t = t_in.get(c.get("id")) if not tr.get("hidden") else None
                special = bool(in_t and in_t[0] in SPECIAL_TRANSITIONS)
                vs = _vfx_spec(c)
                vp = _vfx_parts(vs[0], vs[1], dur, H) if vs else None
                plan = _motion_plan(c, dur, extra, fps)       # keyframes / clip animations, sampled at the output frame rate
                if plan and special:
                    plan.pop("scale", None)                   # those two transitions run per-frame filters that cannot take frames whose size changes
                if abs(s - 1) > 0.001 and not (plan and "scale" in plan):
                    ch.append(f"scale=trunc(iw*{s:.4f}/2)*2:trunc(ih*{s:.4f}/2)*2:flags=bilinear")
                chroma = c.get("chroma") or {}
                if typ == "video" and chroma.get("enabled"):
                    color = str(chroma.get("color") or "#00ff00").lstrip("#")
                    if len(color) != 6 or any(chh not in "0123456789abcdefABCDEF" for chh in color):
                        color = "00ff00"
                    try:
                        similarity = min(1.0, max(0.00001, float(chroma.get("similarity", .12))))
                    except (TypeError, ValueError):
                        similarity = .12
                    try:
                        blend = min(1.0, max(0.0, float(chroma.get("blend", .08))))
                    except (TypeError, ValueError):
                        blend = .08
                    ch.append(f"chromakey=0x{color}:{similarity:.4f}:{blend:.4f}")
                fx = c.get("fx") or {}
                if fx.get("bright") or fx.get("contrast", 1) != 1 or fx.get("sat", 1) != 1:
                    ch.append(f"eq=brightness={float(fx.get('bright', 0)):.3f}:contrast={float(fx.get('contrast', 1)):.3f}:saturation={float(fx.get('sat', 1)):.3f}")
                if fx.get("gray"):
                    ch.append("hue=s=0")
                if fx.get("warm"):
                    w = float(fx["warm"])
                    ch.append(f"colorbalance=rm={w * .35:.3f}:rh={w * .2:.3f}:bm={-w * .35:.3f}:bh={-w * .2:.3f}")
                if fx.get("blur"):
                    ch.append(f"gblur=sigma={max(.5, float(fx['blur']) / 100 * H):.2f}:steps=2")
                if fx.get("vignette"):
                    ch.append("vignette=PI/4")
                # optional keys of the extra filters: absent or neutral values add nothing, so older projects render as before
                sepia = min(1.0, max(0.0, _fnum(fx.get("sepia"), 0.0)))
                if sepia:
                    ch.append(_sepia_mixer(sepia))
                if _fnum(fx.get("hue"), 0.0):
                    ch.append(f"hue=h={_fnum(fx.get('hue'), 0.0):.1f}")
                gamma = _fnum(fx.get("gamma"), 1.0)
                if gamma != 1.0 and gamma > 0:
                    ch.append(f"eq=gamma={min(10.0, max(0.1, gamma)):.3f}")
                tint = min(1.0, max(-1.0, _fnum(fx.get("tint"), 0.0)))
                if tint:
                    ch.append(f"colorbalance=gm={-tint * .3:.3f}:gh={-tint * .15:.3f}")
                sharpen = min(3.0, max(0.0, _fnum(fx.get("sharpen"), 0.0)))
                if sharpen:
                    ch.append(f"unsharp=5:5:{sharpen:.3f}:5:5:0.000")
                grain = int(min(80.0, max(0.0, _fnum(fx.get("grain"), 0.0))))
                if grain:
                    ch.append(f"noise=alls={grain}:allf=t")
                if fx.get("invert"):
                    ch.append("negate")
                ch.append("format=yuva420p")
                if vp and vp["pix"]:
                    ch += vp["pix"] + ["format=yuva420p"]
                if c.get("flipH") is True:          # flip the finished layer, then rotate: same order as the preview's CSS transform
                    ch.append("hflip")
                if c.get("flipV") is True:
                    ch.append("vflip")
                if plan and "rot" in plan:
                    # a moving angle has no fixed bounding box: rotate inside the square that fits any angle (overlay re-centres it)
                    side = "'ceil(hypot(iw,ih)/2)*2'"
                    ch.append(f"rotate=a='({_piecewise_expr(plan['rot'], 0)})*PI/180':c=none:ow={side}:oh={side}")
                elif c.get("rot"):
                    rad = float(c["rot"]) * math.pi / 180
                    ch.append(f"rotate={rad:.5f}:c=none:ow=rotw({rad:.5f}):oh=roth({rad:.5f})")
                if extra:
                    ch.append(f"tpad=stop_mode=clone:stop_duration={extra:.3f}")   # no more source media: hold the last frame
                ch.append(f"trim=duration={dur + extra:.3f}")
                fi, fo = float(c.get("fadeIn", 0)), float(c.get("fadeOut", 0))
                if fi > 0:
                    ch.append(f"fade=t=in:st=0:d={fi:.2f}:alpha=1")
                if out_t:
                    if out_t[0] == "black":
                        ch.append(f"fade=t=out:st={dur:.3f}:d={extra / 2:.3f}:alpha=1")
                elif fo > 0:
                    ch.append(f"fade=t=out:st={max(0, dur - fo):.3f}:d={fo:.2f}:alpha=1")
                if in_t and in_t[0] == "fade":
                    ch.append(f"fade=t=in:st=0:d={in_t[1]:.3f}:alpha=1")
                elif in_t and in_t[0] == "black":
                    ch.append(f"fade=t=in:st={in_t[1] / 2:.3f}:d={in_t[1] / 2:.3f}:alpha=1")
                elif in_t:
                    ch += _transition_in_filters(in_t[0], in_t[1], W, H)
                if out_t:
                    ch += _transition_out_filters(out_t[0], dur, out_t[1], W, H)
                if plan and "opacity" in plan:
                    # overlay and colorchannelmixer take no time expression: step the alpha gain once per output frame with sendcmd
                    cmds, first = _opacity_commands(plan["opacity"], fps)
                    ch += [f"sendcmd=c='{cmds}'", f"colorchannelmixer@mo=aa={first:.3f}"]
                elif float(c.get("opacity", 1)) < 0.995:
                    ch.append(f"colorchannelmixer=aa={float(c['opacity']):.3f}")
                e = _piecewise_expr(plan["scale"], 0) if plan and "scale" in plan else None
                if vp and vp["zoom"] and not special:                      # an effect's zoom multiplies the clip's own scale animation
                    vz = vp["zoom"].replace("@T@", "t")
                    e = f"({e})*({vz})" if e else vz
                if e:
                    # last in the chain: the frame size changes per frame, which only the overlay below accepts
                    ch.append(f"scale=w='max(2,trunc(iw*({e})/2)*2)':h='max(2,trunc(ih*({e})/2)*2)':eval=frame:flags=bilinear")
                xe, ye = f"main_w*{float(c.get('x', .5)):.4f}-overlay_w/2", f"main_h*{float(c.get('y', .5)):.4f}-overlay_h/2"
                if plan and "x" in plan:
                    xe = f"main_w*({_piecewise_expr(plan['x'], s0)})-overlay_w/2"
                if plan and "y" in plan:
                    ye = f"main_h*({_piecewise_expr(plan['y'], s0)})-overlay_h/2"
                if vp and vp["dx"]:
                    xe += f"+main_w*({vp['dx'].replace('@T@', f'(t-{s0:.3f})')})"
                if vp and vp["dy"]:
                    ye += f"+main_h*({vp['dy'].replace('@T@', f'(t-{s0:.3f})')})"
                if out_t and out_t[0] == "push":
                    xe += f"-main_w*min(1,max(0,(t-{e0:.3f})/{out_t[1]:.3f}))"       # the outgoing clip is pushed out to the left
                seq += 1
                blend = _blend_mode(c)
                if special:
                    # the effect needs per-frame expressions: run it on the first T seconds only, then overlay the rest untouched
                    T = in_t[1]
                    fc.append(f"[{k}:v]{','.join(ch)}[vp{seq}]")
                    fc.append(f"[vp{seq}]split=2[vh{seq}][vr{seq}]")
                    fx_head = _special_head(in_t[0], T)
                    vzs = ""
                    if vp and vp["zoom"]:                       # the effect's zoom runs after the pieces are back on the timeline clock
                        z = vp["zoom"].replace("@T@", f"(t-{s0:.3f})")
                        vzs = f",scale=w='max(2,trunc(iw*({z})/2)*2)':h='max(2,trunc(ih*({z})/2)*2)':eval=frame:flags=bilinear"
                    fc.append(f"[vh{seq}]trim=duration={T:.3f},setpts=PTS-STARTPTS,{fx_head},setpts=PTS-STARTPTS+{s0:.3f}/TB{vzs}[vi{seq}]")
                    fc.append(f"[vr{seq}]trim=start={T:.3f},setpts=PTS-STARTPTS+{s0 + T:.3f}/TB{vzs}[vt{seq}]")
                    if blend:
                        _blend_layer(fc, cur, f"vi{seq}", f"bh{seq}", blend, _q(xe), _q(ye), W, H, fps, D, s0, s0 + T, f"oh{seq}")
                        _blend_layer(fc, f"oh{seq}", f"vt{seq}", f"bt{seq}", blend, _q(xe), _q(ye), W, H, fps, D, s0 + T, e0 + extra, f"o{seq}")
                    else:
                        fc.append(f"[{cur}][vi{seq}]overlay=x={_q(xe)}:y={_q(ye)}:eof_action=pass:format=auto:"
                                  f"enable='between(t,{s0:.3f},{s0 + T:.3f})'[oh{seq}]")
                        fc.append(f"[oh{seq}][vt{seq}]overlay=x={_q(xe)}:y={_q(ye)}:eof_action=pass:format=auto:"
                                  f"enable='between(t,{s0 + T:.3f},{e0 + extra:.3f})'[o{seq}]")
                else:
                    ch.append(f"setpts=PTS-STARTPTS+{s0:.3f}/TB")
                    fc.append(f"[{k}:v]{','.join(ch)}[v{seq}]")
                    if in_t and in_t[0] in ("slide", "push"):
                        xe = f"{xe}+main_w*max(0,1-(t-{s0:.3f})/{in_t[1]:.3f})"
                    elif in_t and in_t[0] == "slideright":
                        xe = f"{xe}-main_w*max(0,1-(t-{s0:.3f})/{in_t[1]:.3f})"
                    elif in_t and in_t[0] == "slideup":
                        ye = f"{ye}+main_h*max(0,1-(t-{s0:.3f})/{in_t[1]:.3f})"
                    elif in_t and in_t[0] == "slidedown":
                        ye = f"{ye}-main_h*max(0,1-(t-{s0:.3f})/{in_t[1]:.3f})"
                    if blend:
                        _blend_layer(fc, cur, f"v{seq}", f"bl{seq}", blend, _q(xe), _q(ye), W, H, fps, D, s0, e0 + extra, f"o{seq}")
                    else:
                        fc.append(f"[{cur}][v{seq}]overlay=x={_q(xe)}:"
                                  f"y={_q(ye)}:eof_action=pass:format=auto:"
                                  f"enable='between(t,{s0:.3f},{e0 + extra:.3f})'[o{seq}]")
                cur = f"o{seq}"
            # ---- audio ----
            has_a = typ == "audio" or (typ == "video" and a.get("has_audio"))
            if has_a and not tr.get("muted") and not c.get("mute"):
                vol = float(c.get("vol", 1))
                ac = [f"asetpts=PTS-STARTPTS"]
                aopts = audio_options(c)
                if abs(speed - 1) > 0.001:
                    if aopts and aopts["pitchWithSpeed"]:
                        ac += ["aresample=48000", f"asetrate={48000 * speed:.1f}"]   # tape style: pitch follows speed
                    else:
                        ac.append(_atempo(speed))
                ac += ["aresample=48000", "aformat=sample_fmts=fltp:channel_layouts=stereo", f"atrim=duration={dur:.3f}"]
                fx_chain = _treatment_chain(aopts) if aopts else []
                if fx_chain:
                    ac += fx_chain + ["aresample=48000", "aformat=sample_fmts=fltp:channel_layouts=stereo", f"atrim=duration={dur:.3f}"]
                vol_expr = _volume_expr(c.get("volKeys"), dur)
                if vol_expr:
                    ac.append(f"volume='{vol:.3f}*({vol_expr})':eval=frame")
                elif abs(vol - 1) > 0.001:
                    ac.append(f"volume={vol:.3f}")
                fi, fo = float(c.get("fadeIn", 0)), float(c.get("fadeOut", 0))
                if fi > 0:
                    ac.append(f"afade=t=in:st=0:d={fi:.2f}")
                if fo > 0:
                    ac.append(f"afade=t=out:st={max(0, dur - fo):.3f}:d={fo:.2f}")
                ms = int(s0 * 1000)
                if ms > 0:
                    ac.append(f"adelay={ms}|{ms}")
                lab = f"a{len(audio_labels)}"
                a_in = f"{k}:a"
                if ramp:                     # cut the audio at the segment boundaries, change each piece's speed, and join them again
                    n_seg = len(ramp_segs)
                    fc.append(f"[{k}:a]asetpts=PTS-STARTPTS,aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,asplit={n_seg}"
                              + "".join(f"[ra{k}x{i}]" for i in range(n_seg)))
                    for i, seg in enumerate(ramp_segs):
                        piece = f"atrim=start={seg['src0']:.6f}:end={seg['src1']:.6f},asetpts=PTS-STARTPTS"
                        if abs(seg["speed"] - 1) > 0.001:
                            piece += f",aresample=48000,asetrate={48000 * seg['speed']:.1f},aresample=48000" if aopts and aopts["pitchWithSpeed"] else "," + _atempo(seg["speed"])
                        fc.append(f"[ra{k}x{i}]{piece}[rb{k}x{i}]")
                    fc.append("".join(f"[rb{k}x{i}]" for i in range(n_seg)) + f"concat=n={n_seg}:v=0:a=1[rc{k}]")
                    a_in = f"rc{k}"
                fc.append(f"[{a_in}]{','.join(ac)}[{lab}]")
                audio_labels.append(lab)
                audio_sources.append({"label": lab, "duck": bool(c.get("duck")),
                                      "speech": (typ == "video" and bool(a.get("has_audio"))) or (typ == "audio" and not c.get("duck"))})

    if big_upscale:
        warns.append("Algún clip se agranda mucho respecto a su resolución original: se verá algo suave.")
    # emojis over captions: colour PNGs (libass would draw them in one colour), one input per distinct emoji
    uses = emojis.plan(proj, W, H, D)
    for code in sorted({u["code"] for u in uses}):
        mine = [u for u in uses if u["code"] == code]
        inputs += ["-loop", "1", "-t", f"{D:.3f}", "-i", str(emojis.png(code))]
        k = n_in
        n_in += 1
        fc.append(f"[{k}:v]format=rgba,split={len(mine)}" + "".join(f"[em{k}x{i}]" for i in range(len(mine)))
                  if len(mine) > 1 else f"[{k}:v]format=rgba[em{k}x0]")
        for i, u in enumerate(mine):
            fc.append(f"[em{k}x{i}]scale={u['size']}:{u['size']}[es{k}x{i}]")
            fc.append(f"[{cur}][es{k}x{i}]overlay=x={u['x']}:y={u['y']}:eof_action=pass:format=auto:"
                      f"enable='between(t,{u['start']:.3f},{u['end']:.3f})'[eo{k}x{i}]")
            cur = f"eo{k}x{i}"
    # texto y subtítulos (ASS)
    has_ass = any(c["type"] in ("text", "caption") for c in proj["clips"])
    if has_ass:
        fc.append(f"[{cur}]ass=subs.ass{_fonts_option()}[vout]")
    else:
        fc.append(f"[{cur}]null[vout]")
    maps = ["-map", "[vout]"]
    if audio_labels:
        output_labels = [entry["label"] for entry in audio_sources]
        duck_indices = [i for i, entry in enumerate(audio_sources) if entry["duck"]]
        speech_indices = [i for i, entry in enumerate(audio_sources) if entry["speech"]]
        if duck_indices and speech_indices:
            speech_labels = []
            for i, source_index in enumerate(speech_indices):
                sc_label, mix_label = f"scvoice{i}", f"mixvoice{i}"
                fc.append(f"[{audio_sources[source_index]['label']}]asplit=2[{sc_label}][{mix_label}]")
                speech_labels.append(sc_label)
                output_labels[source_index] = mix_label
            speech_input = "".join(f"[{label}]" for label in speech_labels)
            fc.append(f"{speech_input}amix=inputs={len(speech_labels)}:normalize=0:dropout_transition=0[speech]" if len(speech_labels) > 1 else f"[{speech_labels[0]}]anull[speech]")
            side_labels = [f"side{i}" for i in range(len(duck_indices))]
            if len(side_labels) > 1:
                fc.append(f"[speech]asplit={len(side_labels)}" + "".join(f"[{label}]" for label in side_labels))
            else:
                side_labels[0] = "speech"
            for index, side_label in zip(duck_indices, side_labels):
                duck_label = f"duck{index}"
                fc.append(f"[{audio_sources[index]['label']}][{side_label}]sidechaincompress=threshold=0.06:ratio=8:attack=15:release=280:makeup=1[{duck_label}]")
                output_labels[index] = duck_label
        if len(output_labels) == 1:
            fc.append(f"[{output_labels[0]}]apad=whole_dur={D:.3f}[aout]")
        else:
            mix = "".join(f"[{label}]" for label in output_labels)
            fc.append(f"{mix}amix=inputs={len(output_labels)}:normalize=0:dropout_transition=0,apad=whole_dur={D:.3f}[aout]")
        maps += ["-map", "[aout]"]
    else:
        inputs += ["-f", "lavfi", "-t", f"{D:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
        maps += ["-map", f"{n_in}:a"]
    return inputs, maps, ";\n".join(fc), warns, D, has_ass


def window_args(window, D):
    """Output-side trim for previews: (["-ss", start, "-t", length], length) or ([], D) for a full render.
    Trimming after the filter graph keeps every layer (captions, overlays, audio) in sync."""
    if not window:
        return [], D
    start = float(window[0])
    length = max(0.0, min(float(window[1]), D - start))
    return ["-ss", f"{start:.3f}", "-t", f"{length:.3f}"], length


def cleanup_render_dirs():
    """Remove render folders left by a run that was killed mid-render; called once at startup, before any job."""
    for d in TEMP.glob("render_*"):
        shutil.rmtree(d, ignore_errors=True)


def render_project(proj, assets, opts, upd, out_path):
    """assets: dict id -> fila de assets. opts: resolution, fps, quality."""
    res = opts.get("resolution", "1080")
    W, H = out_size(proj.get("aspect", "9:16"), res)
    fps = int(opts.get("fps") or proj.get("fps") or 30)
    quality = opts.get("quality", "alta")
    codec = opts.get("codec") or "h264"
    mode = opts.get("encoderMode")
    video_args = encoders.export_args(codec, quality, opts)
    using_gpu = video_args[1] in encoders.HARDWARE[codec]
    inputs, maps, graph, warns, D, has_ass = build_command(proj, assets, W, H, fps, opts.get("window"))
    work = TEMP / f"render_{abs(hash(str(out_path))) % 10**8}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)
    try:
        if has_ass:
            (work / "subs.ass").write_text(build_ass(proj, W, H, D), encoding="utf-8")
        win, out_len = window_args(opts.get("window"), D)

        def encode(args, fallback=False):
            prefix, filters, streams = inputs, graph, maps
            if args[1].endswith("_vaapi"):
                device = encoders.vaapi_device(args[1])
                if not device:
                    raise RuntimeError("VAAPI device creation failed")
                prefix = ["-vaapi_device", device, *inputs]
                # Composite in software first. Only upload the final video stream.
                filters += f";\n[vout]{encoders.VAAPI_UPLOAD}[uploaded]"
                streams = ["[uploaded]" if item == "[vout]" else item for item in maps]
            (work / "graph.txt").write_text(filters, encoding="utf-8")
            tail = (win or ["-t", f"{D:.3f}"]) + ["-r", str(fps)] + args + [
                "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out_path)]
            message = ("GPU no disponible. Usando CPU" if fallback else "Renderizando") + f" ({args[1]})…"
            upd(5, message)
            # Older FFmpeg versions use -filter_complex_script.
            for flag in ("-/filter_complex", "-filter_complex_script"):
                try:
                    run_ffmpeg(prefix + [flag, "graph.txt"] + streams + tail, out_len,
                               lambda f: upd(5 + f * 94, message), cwd=str(work))
                    return
                except RuntimeError as exc:
                    if flag == "-filter_complex_script" or not any(
                            msg in str(exc) for msg in ("Unrecognized option", "Option not found")):
                        raise

        fallback = mode == "auto" and not using_gpu
        try:
            encode(video_args, fallback)
        except RuntimeError as exc:
            # Never rerun input, filter, disk or cancellation failures on the CPU.
            if not using_gpu or not encoders.hardware_failure(video_args[1], exc):
                raise
            if mode == "gpu":
                raise RuntimeError(f"{encoders.gpu_error(codec)} {exc}") from exc
            if mode != "auto" or not encoders.software_encoder(codec):
                raise
            video_args = encoders.video_args(codec, quality)
            fallback = True
            encode(video_args, fallback)
        if fallback:
            warns.append(f"GPU no disponible para este video. Se usó CPU ({video_args[1]}).")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return {"encoder": video_args[1], "width": W, "height": H, "fps": fps, "duration_ms": int(out_len * 1000), "warning": " ".join(warns) or None}
