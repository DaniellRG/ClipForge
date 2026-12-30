"""Built-in sound effects synthesized locally with FFmpeg."""
import threading
import uuid
from pathlib import Path

from . import ingest
from .config import IMPORTS
from .db import one
from .ffmpeg_utils import run_ffmpeg

# name -> (label shown in the UI, lavfi source graph)
LIBRARY = {
    "whoosh": ("Whoosh", "anoisesrc=d=0.6:c=pink:a=0.9,highpass=f=250,lowpass=f=2800,"
                         "afade=t=in:d=0.35:curve=qsin,afade=t=out:st=0.35:d=0.25:curve=qsin,volume=2.5"),
    "pop": ("Pop", "aevalsrc='0.8*sin(2*PI*(380*t+40*(1-exp(-t*30))))*exp(-t*22)':d=0.18:s=48000"),
    "click": ("Clic", "aevalsrc='0.9*sin(2*PI*2200*t)*exp(-t*180)':d=0.04:s=48000"),
    "swoosh": ("Swoosh", "anoisesrc=d=0.35:c=white:a=0.9,bandpass=f=3200:width_type=h:w=2600,"
                         "afade=t=in:d=0.15:curve=qsin,afade=t=out:st=0.15:d=0.2:curve=qsin,volume=2.5"),
    "ding": ("Ding", "aevalsrc='0.5*(sin(2*PI*1318.5*t)+0.5*sin(2*PI*2637*t)+0.25*sin(2*PI*3955.5*t))*exp(-t*3.5)':d=1.2:s=48000"),
    "impact": ("Golpe grave", "aevalsrc='0.9*sin(2*PI*(52*t+6*(1-exp(-42*t))))*exp(-8*t)':d=0.8:s=48000"),
    "laser": ("Láser", "aevalsrc='0.6*sin(2*PI*(120*t+270*(1-exp(-10*t))))*exp(-9*t)':d=0.55:s=48000"),
    "static": ("Interferencia", "anoisesrc=d=0.48:c=white:a=0.4:seed=37,highpass=f=900,afade=t=out:st=0.35:d=0.13"),
    "boing": ("Resorte", "aevalsrc='0.7*sin(2*PI*225*t+13*sin(54*t)*exp(-3*t))*exp(-5*t)':d=1:s=48000"),
    "fail": ("Fracaso", "aevalsrc='0.65*tanh(3*sin(2*PI*(320*t-125*t*t)))*exp(-3*t)':d=1.1:s=48000"),
    "panic": ("Pánico", "aevalsrc='0.45*sin(2*PI*810*t+38*sin(43*t))*sin(PI*t)':d=1:s=48000"),
    "crickets": ("Grillos", "aevalsrc='0.4*sin(2*PI*3750*t)*pow(sin(PI*16*t),4)*pow(sin(PI*2*t),8)':d=1.5:s=48000"),
}

_lock = threading.Lock()


def listing():
    return [{"name": name, "label": label} for name, (label, _graph) in LIBRARY.items()]


def _existing(name):
    row = one("SELECT id,path FROM assets WHERE source_type='sfx' AND source_url=? ORDER BY id DESC", (f"sfx:{name}",))
    return row["id"] if row and Path(row["path"]).is_file() else None


def ensure(name):
    """Return (asset_id, created) for a library effect, synthesizing and registering it on first use."""
    if name not in LIBRARY:
        raise KeyError(name)
    with _lock:
        aid = _existing(name)
        if aid:
            return aid, False
        dest = IMPORTS / f"sfx_{name}_{uuid.uuid4().hex[:8]}.wav"
        try:
            run_ffmpeg(["-f", "lavfi", "-i", LIBRARY[name][1], "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le", str(dest)])
            result = ingest.register_asset(LIBRARY[name][0], dest, "sfx", f"sfx:{name}", lambda *_: None)
        except Exception:
            dest.unlink(missing_ok=True)
            raise
        return result["asset_id"], True
