"""Convierte el proyecto (pistas + clips) en un comando FFmpeg y lo renderiza."""
import math, re, shutil
from pathlib import Path
from . import faces
from .config import TEMP
from .ffmpeg_utils import run_ffmpeg
from .subs_ass import build_ass

CRF = {"alta": 18, "media": 23, "ligera": 28}
PRESET = {"alta": "medium", "media": "veryfast", "ligera": "ultrafast"}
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
            if typ == "image":
                inputs += ["-loop", "1", "-t", f"{dur + .1:.3f}", "-i", a["path"]]
            else:
                inputs += ["-ss", f"{float(c.get('in', 0)):.3f}", "-t", f"{dur * speed + .1:.3f}", "-i", a["path"]]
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
                if c.get("rot"):
                    rad = float(c["rot"]) * math.pi / 180
                    ch.append(f"rotate={rad:.5f}:c=none:ow=rotw({rad:.5f}):oh=roth({rad:.5f})")
                ch.append(f"trim=duration={dur:.3f}")
                fi, fo = float(c.get("fadeIn", 0)), float(c.get("fadeOut", 0))
                if fi > 0:
                    ch.append(f"fade=t=in:st=0:d={fi:.2f}:alpha=1")
                if fo > 0:
                    ch.append(f"fade=t=out:st={max(0, dur - fo):.3f}:d={fo:.2f}:alpha=1")
                if float(c.get("opacity", 1)) < 0.995:
                    ch.append(f"colorchannelmixer=aa={float(c['opacity']):.3f}")
                ch.append(f"setpts=PTS-STARTPTS+{s0:.3f}/TB")
                seq += 1
                fc.append(f"[{k}:v]{','.join(ch)}[v{seq}]")
                fc.append(f"[{cur}][v{seq}]overlay=x=main_w*{float(c.get('x', .5)):.4f}-overlay_w/2:"
                          f"y=main_h*{float(c.get('y', .5)):.4f}-overlay_h/2:eof_action=pass:format=auto:"
                          f"enable='between(t,{s0:.3f},{e0:.3f})'[o{seq}]")
                cur = f"o{seq}"
            # ---- audio ----
            has_a = typ == "audio" or (typ == "video" and a.get("has_audio"))
            if has_a and not tr.get("muted") and not c.get("mute"):
                vol = float(c.get("vol", 1))
                ac = [f"asetpts=PTS-STARTPTS"]
                if abs(speed - 1) > 0.001:
                    ac.append(_atempo(speed))
                ac += ["aresample=48000", "aformat=sample_fmts=fltp:channel_layouts=stereo", f"atrim=duration={dur:.3f}"]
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
    inputs, maps, graph, warns, D, has_ass = build_command(proj, assets, W, H, fps)
    work = TEMP / f"render_{abs(hash(str(out_path))) % 10**8}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)
    try:
        if has_ass:
            (work / "subs.ass").write_text(build_ass(proj, W, H, D), encoding="utf-8")
        (work / "graph.txt").write_text(graph, encoding="utf-8")
        win, out_len = window_args(opts.get("window"), D)
        tail = (win or ["-t", f"{D:.3f}"]) + ["-r", str(fps), "-c:v", "libx264", "-preset", PRESET.get(quality, "medium"),
                "-crf", str(CRF.get(quality, 18)), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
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
