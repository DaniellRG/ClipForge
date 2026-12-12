"""Fábrica de proyectos (mismo formato JSON que usa el editor del navegador)."""
from . import ai


def default_project(name="Proyecto sin título", aspect="9:16"):
    vertical = aspect in ("9:16", "4:5", "3:4")
    return {
        "name": name, "aspect": aspect, "fps": 30, "bg": "#000000",
        "tracks": [{"id": "tx", "kind": "text", "name": "Texto"},
                   {"id": "v1", "kind": "video", "name": "Video 1"},
                   {"id": "a1", "kind": "audio", "name": "Audio 1"}],
        "clips": [], "captionStyle": ai.caption_style("karaoke", vertical),
    }


def video_clip(track, asset, start, dur, in_s, **kw):
    c = {"id": ai.uid(), "track": track, "type": "video", "asset": asset["id"], "start": start, "dur": dur, "in": in_s,
         "speed": 1, "vol": 1, "x": .5, "y": .5, "scale": 1, "rot": 0, "opacity": 1, "fit": "fill", "crop": None,
         "keys": None, "fx": {}, "fadeIn": 0, "fadeOut": 0}
    c.update(kw)
    return c


def from_range(asset, start_s, end_s, aspect="9:16", layout="fill", style="karaoke", name=None, keys=None, captions=True):
    """Proyecto listo: un trozo del video + subtítulos automáticos (si hay transcripción)."""
    p = default_project(name or f"Clip {start_s:.0f}s", aspect)
    vertical = aspect in ("9:16", "4:5", "3:4")
    p["captionStyle"] = ai.caption_style(style, vertical)
    dur = end_s - start_s
    t = p["tracks"]
    t.insert(0, {"id": "cap", "kind": "text", "name": "Subtítulos"})
    if layout == "blur" and asset["kind"] == "video":
        t.insert(t.index(next(x for x in t if x["id"] == "a1")), {"id": "v2", "kind": "video", "name": "Fondo"})
        p["clips"].append(video_clip("v1", asset, 0, dur, start_s, fit="fit"))
        p["clips"].append(video_clip("v2", asset, 0, dur, start_s, fit="fill", scale=1.15, mute=True, fx={"blur": 3, "bright": -.08}))
    else:
        p["clips"].append(video_clip("v1", asset, 0, dur, start_s, fit="fill", keys=keys if layout == "follow" else None))
    if captions and asset.get("transcribed"):
        for ln in ai.caption_lines(asset["id"], int(start_s * 1000), int(end_s * 1000), vertical):
            s = ln["src_start"] - start_s
            d = min(dur - s, ln["src_end"] - ln["src_start"])
            if d <= 0.05:
                continue
            p["clips"].append({"id": ai.uid(), "track": "cap", "type": "caption", "start": round(s, 3), "dur": round(d, 3),
                               "x": .5, "y": .74 if vertical else .85, "scale": 1, "rot": 0, "opacity": 1,
                               "caption": {"words": ln["words"]}})
    return p
