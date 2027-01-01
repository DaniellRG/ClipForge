"""Export video encoders: which ones this FFmpeg offers, option validation and the FFmpeg arguments for each.

Software encoders are listed from `ffmpeg -encoders`. A hardware encoder is offered only after a tiny test encode
succeeds on this PC (a driver or GPU can be missing even when the build lists the encoder). Both results are cached
for the life of the process."""
import os
import re
import sys
import threading
from functools import lru_cache
from pathlib import Path

from .ffmpeg_utils import ffbin, run_capture

# H.264 values are the long-standing defaults: exports without a codec must keep producing the same arguments.
CRF = {"alta": 18, "media": 23, "ligera": 28}
PRESET = {"alta": "medium", "media": "veryfast", "ligera": "ultrafast"}

CODECS = ("h264", "hevc", "av1")
CODEC_LABELS = {"h264": "H.264", "hevc": "HEVC (H.265)", "av1": "AV1"}
CODEC_NOTES = {
    "h264": "Compatible con casi todo (celulares, redes sociales, televisores). Archivos más pesados.",
    "hevc": "Archivos hasta un 40 % más livianos. Se ve en celulares y TV recientes; en algunas PCs viejas puede necesitar un reproductor como VLC.",
    "av1": "El más liviano, pero tarda más en exportar. Lo reproducen los navegadores y celulares recientes; algunas redes sociales todavía no lo aceptan.",
}
RESOLUTIONS = ("480", "720", "1080", "1440", "2160")
MAX_FPS = 60

# Preference order: the first encoder that exists (software) or passes the test encode (hardware) wins.
SOFTWARE = {"h264": ("libx264",), "hevc": ("libx265",), "av1": ("libsvtav1", "libaom-av1")}
HARDWARE = {"h264": ("h264_nvenc", "h264_qsv", "h264_amf", "h264_vaapi"),
            "hevc": ("hevc_nvenc", "hevc_qsv", "hevc_amf", "hevc_vaapi"),
            "av1": ("av1_nvenc", "av1_qsv", "av1_amf", "av1_vaapi")}

# quality name -> value, per encoder family
_X265_CRF = {"alta": 20, "media": 25, "ligera": 30}
_SVT_CRF = {"alta": 28, "media": 34, "ligera": 40}
_SVT_PRESET = {"alta": 6, "media": 8, "ligera": 11}
_AOM_CPU = {"alta": 4, "media": 6, "ligera": 8}
_NV_PRESET = {"alta": "p5", "media": "p3", "ligera": "p1"}
_NV_CQ = {"alta": 24, "media": 28, "ligera": 32}
_QSV_Q = {"alta": 23, "media": 27, "ligera": 31}
_AMF_Q = {"alta": 22, "media": 26, "ligera": 30}
_AMF_MODE = {"alta": "quality", "media": "balanced", "ligera": "speed"}

LINUX = sys.platform.startswith("linux")
VAAPI_UPLOAD = "format=nv12,hwupload"
_VAAPI_Q = {"alta": 23, "media": 27, "ligera": 31}

_lock = threading.Lock()
_listed = None            # set of encoder names, None until first use
_hw_checked = {}          # encoder name -> bool


def reset_cache():
    global _listed
    vaapi_device.cache_clear()
    with _lock:
        _listed = None
        _hw_checked.clear()


def parse_encoder_list(text):
    """Names of the video encoders in `ffmpeg -hide_banner -encoders` output."""
    return {m.group(1) for m in re.finditer(r"^\s*V[.A-Z]{5}\s+([\w-]+)", text or "", re.M)}


def available_encoders():
    global _listed
    with _lock:
        if _listed is None:
            binary = ffbin("ffmpeg")
            names = set()
            if binary:
                try:
                    proc = run_capture([binary, "-hide_banner", "-encoders"])
                    if proc.returncode == 0:
                        names = parse_encoder_list(proc.stdout)
                except OSError:
                    pass
            _listed = names
        return set(_listed)


def render_nodes():
    try:
        return sorted(str(p) for p in Path("/dev/dri").glob("renderD*") if p.name[7:].isdigit())
    except OSError:
        return []


def can_access(node):
    return os.access(node, os.R_OK | os.W_OK)


def _vaapi_args(name, quality):
    return ["-c:v", name, "-rc_mode", "CQP", "-global_quality", str(_VAAPI_Q[quality])]


@lru_cache(maxsize=len(CODECS))
def vaapi_device(name):
    """Pin each codec to the first accessible DRM node that can encode an uploaded frame."""
    if not LINUX:
        return None
    binary = ffbin("ffmpeg")
    if not binary:
        return None
    for node in render_nodes():
        if not can_access(node):
            continue
        cmd = [binary, "-hide_banner", "-loglevel", "error", "-vaapi_device", node,
               "-f", "lavfi", "-i", "color=s=256x256:r=10:d=0.1", "-frames:v", "1",
               "-vf", VAAPI_UPLOAD, *_vaapi_args(name, "alta"), "-f", "null", "-"]
        try:
            if run_capture(cmd).returncode == 0:
                return node
        except OSError:
            continue
    return None


def hardware_works(name):
    """True when a 0.1 s test encode with this hardware encoder succeeds on this PC (cached)."""
    if name.endswith("_vaapi"):
        return vaapi_device(name) is not None
    with _lock:
        if name in _hw_checked:
            return _hw_checked[name]
    ok = False
    binary = ffbin("ffmpeg")
    if binary:
        # 256x256: some hardware encoders refuse tiny frames.
        cmd = [binary, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=256x256:r=10:d=0.1",
               "-frames:v", "1", "-pix_fmt", "yuv420p", "-c:v", name, "-f", "null", "-"]
        try:
            ok = run_capture(cmd).returncode == 0
        except OSError:
            ok = False
    with _lock:
        _hw_checked[name] = ok
    return ok


def software_encoder(codec):
    """The software encoder for `codec` in this FFmpeg, or None. Keep the H.264 default if listing failed."""
    have = available_encoders()
    if codec == "h264" and not have:
        return "libx264"
    return next((e for e in SOFTWARE[codec] if e in have), None)


def hardware_encoder(codec):
    """The first hardware encoder for `codec` that is listed by this FFmpeg and passes the test encode, or None."""
    have = available_encoders()
    return next((e for e in HARDWARE[codec] if e in have and hardware_works(e)), None)


def codec_options():
    """What the export dialog offers: codecs with at least one working encoder."""
    out = []
    for codec in CODECS:
        soft = software_encoder(codec)
        hard = hardware_encoder(codec)
        if not soft and not hard:
            continue
        out.append({"id": codec, "label": CODEC_LABELS[codec], "note": CODEC_NOTES[codec], "software": soft, "hardware": hard})
    return out


def validate_export_options(opts):
    """Check the codec, resolution, fps and hardware flag of an export request.
    Returns a clean dict (absent fields stay absent); raises ValueError with a Spanish message otherwise."""
    clean = {}
    if "codec" in opts and opts["codec"] is not None:
        if opts["codec"] not in CODECS:
            raise ValueError("El códec de exportación no es válido. Usá H.264, HEVC o AV1.")
        clean["codec"] = opts["codec"]
    if "resolution" in opts and opts["resolution"] is not None:
        if str(opts["resolution"]) not in RESOLUTIONS:
            raise ValueError("La resolución de exportación no es válida. Elegí entre 480p y 4K (2160p).")
        clean["resolution"] = str(opts["resolution"])
    if "fps" in opts and opts["fps"] is not None:
        raw = opts["fps"]
        try:
            if isinstance(raw, bool):
                raise ValueError
            value = float(raw)
            if value != int(value) or not 1 <= value <= MAX_FPS:
                raise ValueError
        except (TypeError, ValueError, OverflowError):
            raise ValueError(f"Los fotogramas deben ser un número entero entre 1 y {MAX_FPS}.") from None
        clean["fps"] = int(value)
    if "hardware" in opts and opts["hardware"] is not None:
        if not isinstance(opts["hardware"], bool):
            raise ValueError("La opción de usar la placa de video debe ser verdadero o falso.")
        clean["hardware"] = opts["hardware"]
    if "encoderMode" in opts:
        if opts["encoderMode"] not in ("auto", "gpu", "cpu"):
            raise ValueError("Elegí Automático, GPU o CPU para la codificación.")
        clean["encoderMode"] = opts["encoderMode"]
    return clean


def resolve_encoder(codec, hardware=False):
    """Encoder name for the request. A hardware request falls back to software when no hardware encoder works.
    Raises ValueError (Spanish) when this FFmpeg has no encoder for the codec."""
    if hardware:
        hard = hardware_encoder(codec)
        if hard:
            return hard
    soft = software_encoder(codec)
    if not soft:
        raise ValueError(f"Tu FFmpeg no incluye un codificador para {CODEC_LABELS[codec]}. Elegí otro códec.")
    return soft


def gpu_error(codec):
    hint = " Verificá el acceso a /dev/dri/renderD* para VAAPI." if LINUX else ""
    return (f"GPU no disponible para {CODEC_LABELS[codec]}. "
            "Elegí CPU u otro códec o actualizá el controlador." + hint)


def export_args(codec, quality, opts):
    """Preserve the original boolean API for older projects, jobs and previews."""
    mode = opts.get("encoderMode")
    if mode is None:
        return video_args(codec, quality, bool(opts.get("hardware")))
    if mode != "cpu" and hardware_encoder(codec):
        return video_args(codec, quality, True)
    if mode == "gpu":
        raise ValueError(gpu_error(codec))
    if not software_encoder(codec):
        raise ValueError(f"CPU no disponible para {CODEC_LABELS[codec]}. Elegí otro códec o GPU.")
    return video_args(codec, quality)


def hardware_failure(encoder, error):
    """Limit retries to encoder errors. FFmpeg may also name the encoder on mux failures."""
    message = str(error).lower()
    if encoder.endswith("_vaapi") and any(key in message for key in (
            "device creation failed", "failed to set value", "hwupload", "va display", "vaapi_device")):
        return True
    if any(key in message for key in ("no space left", "permission denied", "writing trailer",
                                      "writing header", "muxing", "error opening input", "filter graph")):
        return False
    return any(key in message for key in (encoder, "opening encoder", "initializing output stream",
                                          "no capable devices", "amf error", "mfx session", "cannot load nvcuda"))


def video_args(codec, quality, hardware=False):
    """FFmpeg video-encoding arguments (everything from -c:v to the pixel format) for the export."""
    if codec == "h264" and not hardware:
        return ["-c:v", "libx264", "-preset", PRESET.get(quality, "medium"), "-crf", str(CRF.get(quality, 18)), "-pix_fmt", "yuv420p"]
    enc = resolve_encoder(codec, hardware)
    q = quality if quality in CRF else "alta"
    if enc == "libx264":
        args = ["-c:v", enc, "-preset", PRESET[q], "-crf", str(CRF[q])]
    elif enc == "libx265":
        args = ["-c:v", enc, "-preset", PRESET[q], "-crf", str(_X265_CRF[q]), "-x265-params", "log-level=error"]
    elif enc == "libsvtav1":
        args = ["-c:v", enc, "-preset", str(_SVT_PRESET[q]), "-crf", str(_SVT_CRF[q])]
    elif enc == "libaom-av1":
        args = ["-c:v", enc, "-crf", str(_SVT_CRF[q]), "-b:v", "0", "-cpu-used", str(_AOM_CPU[q]), "-row-mt", "1"]
    elif enc.endswith("_nvenc"):
        args = ["-c:v", enc, "-preset", _NV_PRESET[q], "-rc", "vbr", "-cq", str(_NV_CQ[q]), "-b:v", "0"]
    elif enc.endswith("_qsv"):
        args = ["-c:v", enc, "-global_quality", str(_QSV_Q[q])]
    elif enc.endswith("_vaapi"):
        args = _vaapi_args(enc, q)
    else:  # *_amf
        qp = str(_AMF_Q[q])
        args = ["-c:v", enc, "-quality", _AMF_MODE[q], "-rc", "cqp", "-qp_i", qp, "-qp_p", qp]
    if not enc.endswith("_vaapi"):
        args += ["-pix_fmt", "yuv420p"]
    if codec == "hevc":
        args += ["-tag:v", "hvc1"]       # Apple players only open HEVC in mp4 with this tag
    return args
