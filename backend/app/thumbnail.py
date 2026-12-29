"""Thumbnail maker: pick the clip's best frames (sharp, a big face, colour and action) and draw a title over one.

The title is drawn by libass, like the captions, so the export's fonts (and downloaded font packs) work here too."""
import base64
import tempfile
from pathlib import Path

import numpy as np

from .ffmpeg_utils import check_ffmpeg_result, require_tool, run_capture, run_ffmpeg

SAMPLES = 16          # frames looked at, one fast seek each
WIDTH = 640           # analysed at this width
PICKS = 3
SIZES = {"h": (1280, 720), "v": (1080, 1920)}
STYLES = ("impacto", "caja", "brillo")
MAX_TITLE = 120
DARK, FLAT = 25, 15   # mean luminance below DARK or contrast (std) below FLAT: a fade, a black or a blank frame
WEIGHTS = {"sharp": .4, "face": .35, "color": .15, "motion": .1}


def measure(frame, faces, prev):
    """Raw scores of one BGR frame: sharpness, biggest face share and box, colourfulness, change since `prev`."""
    import cv2
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    H, W = gray.shape
    big = max(faces, key=lambda f: f[2] * f[3]) if len(faces) else None
    b, g, r = (frame[:, :, i].astype(np.float32) for i in range(3))
    rg, yb = r - g, .5 * (r + g) - b
    return {"sharp_raw": float(cv2.Laplacian(gray, cv2.CV_64F).var()),
            "face": float(big[2] * big[3] / (W * H)) if big is not None else 0.,
            "face_box": [big[0] / W, big[1] / H, big[2] / W, big[3] / H] if big is not None else None,
            "color": float(np.hypot(rg.std(), yb.std()) + .3 * np.hypot(rg.mean(), yb.mean())),
            "motion": float(np.abs(gray.astype(np.int16) - cv2.cvtColor(prev, cv2.COLOR_BGR2GRAY)).mean()) if prev is not None else 0.,
            "mean": float(gray.mean()), "std": float(gray.std())}


def _norm(samples, key):
    top = max((s[key] for s in samples), default=0) or 1
    return [s[key] / top for s in samples]


def rank(samples, span):
    """The PICKS best samples ({t, sharp, face, color, motion, mean, std}, sharp/color/motion already 0..1), spread in time."""
    ok = [s for s in samples if s["mean"] >= DARK and s["std"] >= FLAT]
    faces = _norm(ok, "face")
    scored = sorted(((sum(WEIGHTS[k] * s[k] for k in ("sharp", "color", "motion")) + WEIGHTS["face"] * f, s) for s, f in zip(ok, faces)),
                    key=lambda x: -x[0])
    gap = span / (PICKS * 2.5)
    out = []
    for _, s in scored:
        if all(abs(s["t"] - o["t"]) >= gap for o in out):
            out.append(s)
        if len(out) == PICKS:
            break
    for _, s in scored:   # a short clip may not fit PICKS spread frames: fill with the next best
        if len(out) == PICKS:
            break
        if s not in out:
            out.append(s)
    return out


def _grab(path, t, w, h):
    p = run_capture([require_tool("ffmpeg"), "-v", "error", "-ss", f"{t:.3f}", "-i", path, "-an", "-frames:v", "1",
                     "-vf", f"scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], text=False)
    check_ffmpeg_result(p, "leer los cuadros del clip")
    return np.frombuffer(p.stdout[:w * h * 3], np.uint8).reshape(h, w, 3) if len(p.stdout) >= w * h * 3 else None


def candidates(path, start, end, src_w, src_h):
    """The best frames of a range: [{t, score parts, face_box, img (JPEG data URL)}]."""
    import cv2
    from .faces import _face_detector, load_cv2
    load_cv2()
    fh = max(2, int(round(WIDTH * src_h / max(1, src_w) / 2)) * 2)
    detect = _face_detector(cv2, (WIDTH, fh))
    span = max(.1, end - start)
    raw, prev = [], None
    for i in range(SAMPLES):
        t = start + span * (i + .5) / SAMPLES
        f = _grab(path, t, WIDTH, fh)
        if f is None:
            continue
        m = measure(f, [tuple(int(v) for v in r) for r in detect(f, cv2.cvtColor(f, cv2.COLOR_BGR2GRAY))], prev)
        raw.append({"t": round(t, 3), "frame": f, **m})
        prev = f
    for key, src in (("sharp", "sharp_raw"), ("color", "color"), ("motion", "motion")):
        for s, v in zip(raw, _norm(raw, src)):
            s[key] = v
    out = []
    for s in rank(raw, span):
        small = cv2.resize(s["frame"], (360, max(2, round(360 * fh / WIDTH))))
        ok, jpg = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 82])
        out.append({"t": s["t"], "face_box": s["face_box"],
                    "img": "data:image/jpeg;base64," + base64.b64encode(jpg.tobytes()).decode() if ok else ""})
    return out


def crop_box(src_w, src_h, ratio, face_box):
    """(x, y, w, h) in source pixels covering `ratio` (w/h), centred on the face when there is one."""
    if src_w / src_h > ratio:
        h, w = src_h, int(round(src_h * ratio))
    else:
        w, h = src_w, int(round(src_w / ratio))
    w, h = min(w, src_w) // 2 * 2, min(h, src_h) // 2 * 2
    cx = (face_box[0] + face_box[2] / 2) * src_w if face_box else src_w / 2
    cy = (face_box[1] + face_box[3] / 2) * src_h if face_box else src_h / 2
    x = int(min(max(0, cx - w / 2), src_w - w))
    y = int(min(max(0, cy - h / 2), src_h - h))
    return x, y, w, h


def _ass_colour(hex_rgb):
    r, g, b = hex_rgb[1:3], hex_rgb[3:5], hex_rgb[5:7]
    return f"&H00{b}{g}{r}&".upper()


def _title_ass(title, W, H, color, style, font):
    fs = int(min(H * .13, W * .11))
    col = _ass_colour(color)
    text = (title or "").replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ").upper()
    if style == "caja":
        st, tags = f"{font},{fs},{col},{col},&H00000000&,&H40000000&,-1,0,0,0,100,100,0,0,3,{int(fs * .22)},0", ""
    elif style == "brillo":
        st, tags = f"{font},{fs},{col},{col},&H00FFFFFF&,&H00000000&,-1,0,0,0,100,100,0,0,1,{max(2, int(fs * .06))},0", "{\\blur6}"
    else:
        st, tags = f"{font},{fs},{col},{col},&H00000000&,&H99000000&,-1,0,0,0,100,100,0,0,1,{max(3, int(fs * .12))},{max(2, int(fs * .06))}", ""
    margin = int(W * .06)
    return (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {W}\nPlayResY: {H}\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n"
            "[V4+ Styles]\nFormat: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,"
            "StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\n"
            f"Style: T,{st},2,{margin},{margin},{int(H * .08)},1\n\n"
            "[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n"
            f"Dialogue: 0,0:00:00.00,0:00:10.00,T,,0,0,0,,{tags}{text}\n")


def render(path, src_w, src_h, t, title, look, size, face_box, out):
    """Write the thumbnail PNG: the frame at `t` cropped to the size, with the title along the bottom."""
    from .timeline_render import _fonts_option
    W, H = SIZES[size]
    x, y, w, h = crop_box(src_w, src_h, W / H, face_box)
    vf = f"crop={w}:{h}:{x}:{y},scale={W}:{H}:flags=lanczos,setsar=1"
    with tempfile.TemporaryDirectory() as d:
        if (title or "").strip():
            Path(d, "title.ass").write_text(_title_ass(title, W, H, look.get("color") or "#FFFFFF", look.get("style") or "impacto",
                                                       look.get("font") or "Arial Black"), encoding="utf-8")
            vf += ",ass=title.ass" + _fonts_option()
        tmp = Path(d, "thumb.png")
        run_ffmpeg(["-ss", f"{t:.3f}", "-i", str(path), "-frames:v", "1", "-an", "-vf", vf, str(tmp)], cwd=d)
        if not tmp.is_file():
            raise RuntimeError("No pude armar la miniatura.")
        Path(out).write_bytes(tmp.read_bytes())
    return out
