"""Convierte el proyecto (pistas + clips) en un comando FFmpeg y lo renderiza."""
import math, re, shutil
from pathlib import Path
from . import faces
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


def _atempo(sp):
    chain = []
    while sp > 2.0:
        chain.append("atempo=2.0"); sp /= 2.0
    while sp < 0.5:
        chain.append("atempo=0.5"); sp /= 0.5
    chain.append(f"atempo={sp:.4f}")
    return ",".join(chain)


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


TRANSITION_TYPES = ("fade", "black", "slide", "wipe", "zoom")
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


def build_command(proj, assets, W, H, fps):
    """Devuelve (args_ffmpeg_sin_salida, filter_complex_script, warnings, duración)."""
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
                fc.append(f"[{cur}]drawbox=x={x}:y={y}:w={bw}:h={bh}:color={_col(sh.get('color', '#ffffff'))}@{float(c.get('opacity', 1)):.2f}"
                          f":t=fill:enable='between(t,{s0:.3f},{e0:.3f})'[o{seq}]")
                cur = f"o{seq}"
                continue
            if typ not in ("video", "image", "audio"):
                continue
            a = assets.get(c.get("asset"))
            if not a:
                raise ValueError(f"El medio #{c.get('asset')} de la línea de tiempo ya no está en la biblioteca. Relocalizalo o quitá ese clip antes de exportar.")
            if not Path(a.get("path") or "").is_file():
                raise ValueError(f"El archivo de “{a.get('name') or 'un medio'}” no está disponible. Relocalizalo o quitá ese clip antes de exportar.")
            speed = float(c.get("speed") or 1)
            speed = min(8.0, max(0.1, speed))
            k = n_in
            out_t = t_out.get(c.get("id")) if typ in ("video", "image") and not tr.get("hidden") else None
            extra = out_t[1] if out_t else 0.0      # the outgoing clip keeps showing while the next one transitions in
            if typ == "image":
                inputs += ["-loop", "1", "-t", f"{dur + extra + .1:.3f}", "-i", a["path"]]
            else:
                inputs += ["-ss", f"{float(c.get('in', 0)):.3f}", "-t", f"{(dur + extra) * speed + .1:.3f}", "-i", a["path"]]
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
                ch.append("setpts=(PTS-STARTPTS)/%s" % f"{speed:.4f}")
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
                if abs(s - 1) > 0.001:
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
                ch.append("format=yuva420p")
                if c.get("flipH") is True:          # flip the finished layer, then rotate: same order as the preview's CSS transform
                    ch.append("hflip")
                if c.get("flipV") is True:
                    ch.append("vflip")
                if c.get("rot"):
                    rad = float(c["rot"]) * math.pi / 180
                    ch.append(f"rotate={rad:.5f}:c=none:ow=rotw({rad:.5f}):oh=roth({rad:.5f})")
                if extra:
                    ch.append(f"tpad=stop_mode=clone:stop_duration={extra:.3f}")   # no more source media: hold the last frame
                ch.append(f"trim=duration={dur + extra:.3f}")
                fi, fo = float(c.get("fadeIn", 0)), float(c.get("fadeOut", 0))
                in_t = t_in.get(c.get("id")) if not tr.get("hidden") else None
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
                if float(c.get("opacity", 1)) < 0.995:
                    ch.append(f"colorchannelmixer=aa={float(c['opacity']):.3f}")
                xe, ye = f"main_w*{float(c.get('x', .5)):.4f}-overlay_w/2", f"main_h*{float(c.get('y', .5)):.4f}-overlay_h/2"
                seq += 1
                blend = _blend_mode(c)
                if in_t and in_t[0] in ("wipe", "zoom"):
                    # the effect needs per-frame expressions: run it on the first T seconds only, then overlay the rest untouched
                    T = in_t[1]
                    fc.append(f"[{k}:v]{','.join(ch)}[vp{seq}]")
                    fc.append(f"[vp{seq}]split=2[vh{seq}][vr{seq}]")
                    if in_t[0] == "wipe":
                        fx_head = f"geq=lum='lum(X,Y)':cb='cb(X,Y)':cr='cr(X,Y)':a='if(lt(X/W,T/{T:.3f}),alpha(X,Y),0)'"
                    else:
                        zs = f"(1+.3*(1-min(1,t/{T:.3f})))"
                        fx_head = (f"fade=t=in:st=0:d={T:.3f}:alpha=1,scale=w='trunc(iw*{zs}/2)*2':h='trunc(ih*{zs}/2)*2':eval=frame")
                    fc.append(f"[vh{seq}]trim=duration={T:.3f},setpts=PTS-STARTPTS,{fx_head},setpts=PTS-STARTPTS+{s0:.3f}/TB[vi{seq}]")
                    fc.append(f"[vr{seq}]trim=start={T:.3f},setpts=PTS-STARTPTS+{s0 + T:.3f}/TB[vt{seq}]")
                    if blend:
                        _blend_layer(fc, cur, f"vi{seq}", f"bh{seq}", blend, xe, ye, W, H, fps, D, s0, s0 + T, f"oh{seq}")
                        _blend_layer(fc, f"oh{seq}", f"vt{seq}", f"bt{seq}", blend, xe, ye, W, H, fps, D, s0 + T, e0 + extra, f"o{seq}")
                    else:
                        fc.append(f"[{cur}][vi{seq}]overlay=x={xe}:y={ye}:eof_action=pass:format=auto:"
                                  f"enable='between(t,{s0:.3f},{s0 + T:.3f})'[oh{seq}]")
                        fc.append(f"[oh{seq}][vt{seq}]overlay=x={xe}:y={ye}:eof_action=pass:format=auto:"
                                  f"enable='between(t,{s0 + T:.3f},{e0 + extra:.3f})'[o{seq}]")
                else:
                    ch.append(f"setpts=PTS-STARTPTS+{s0:.3f}/TB")
                    fc.append(f"[{k}:v]{','.join(ch)}[v{seq}]")
                    if in_t and in_t[0] == "slide":
                        xe = f"'{xe}+main_w*max(0,1-(t-{s0:.3f})/{in_t[1]:.3f})'"
                    if blend:
                        _blend_layer(fc, cur, f"v{seq}", f"bl{seq}", blend, xe, ye, W, H, fps, D, s0, e0 + extra, f"o{seq}")
                    else:
                        fc.append(f"[{cur}][v{seq}]overlay=x={xe}:"
                                  f"y={ye}:eof_action=pass:format=auto:"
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
                fc.append(f"[{k}:a]{','.join(ac)}[{lab}]")
                audio_labels.append(lab)
                audio_sources.append({"label": lab, "duck": bool(c.get("duck")),
                                      "speech": (typ == "video" and bool(a.get("has_audio"))) or (typ == "audio" and not c.get("duck"))})

    if big_upscale:
        warns.append("Algún clip se agranda mucho respecto a su resolución original: se verá algo suave.")
    # texto y subtítulos (ASS)
    has_ass = any(c["type"] in ("text", "caption") for c in proj["clips"])
    if has_ass:
        fc.append(f"[{cur}]ass=subs.ass[vout]")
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


def render_project(proj, assets, opts, upd, out_path):
    """assets: dict id -> fila de assets. opts: resolution, fps, quality."""
    res = opts.get("resolution", "1080")
    W, H = out_size(proj.get("aspect", "9:16"), res)
    fps = int(opts.get("fps") or proj.get("fps") or 30)
    quality = opts.get("quality", "alta")
    video_args = encoders.video_args(opts.get("codec") or "h264", quality, bool(opts.get("hardware")))
    inputs, maps, graph, warns, D, has_ass = build_command(proj, assets, W, H, fps)
    work = TEMP / f"render_{abs(hash(str(out_path))) % 10**8}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)
    try:
        if has_ass:
            (work / "subs.ass").write_text(build_ass(proj, W, H, D), encoding="utf-8")
        (work / "graph.txt").write_text(graph, encoding="utf-8")
        win, out_len = window_args(opts.get("window"), D)
        tail = (win or ["-t", f"{D:.3f}"]) + ["-r", str(fps)] + video_args + ["-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart", str(out_path)]
        upd(5, "Renderizando…")
        # FFmpeg >= 7 usa "-/filter_complex archivo"; las versiones viejas, "-filter_complex_script". Probamos ambas.
        last = None
        for opt in (["-/filter_complex", "graph.txt"], ["-filter_complex_script", "graph.txt"]):
            try:
                run_ffmpeg(inputs + opt + maps + tail, out_len, lambda f: upd(5 + f * 94, "Renderizando…"), cwd=str(work))
                last = None
                break
            except RuntimeError as e:
                last = e
                if "Unrecognized option" not in str(e) and "Option not found" not in str(e):
                    raise
        if last:
            raise last
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return {"width": W, "height": H, "fps": fps, "duration_ms": int(out_len * 1000), "warning": " ".join(warns) or None}
