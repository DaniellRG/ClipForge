"""Bounded cache for the small metadata projection used by the projects list."""
import json
import threading
from collections import OrderedDict


_CACHE_LIMIT = 512
_cache = OrderedDict()
_lock = threading.Lock()


def _preview_asset(clips):
    """Asset of the earliest video/image clip, or None when there is no visual clip."""
    visual = [c for c in clips if isinstance(c, dict) and c.get("type") in ("video", "image")
              and isinstance(c.get("asset"), int) and not isinstance(c.get("asset"), bool)]

    def start(clip):
        value = clip.get("start")
        return value if isinstance(value, (int, float)) else float("inf")

    return min(visual, key=start)["asset"] if visual else None


def _parse(data):
    project = json.loads(data or "{}")
    clips = project.get("clips", []) if isinstance(project, dict) else None
    if not isinstance(clips, list):
        raise ValueError("Project clips must be a list")
    return {
        "aspect": project.get("aspect"),
        "clips": len(clips),
        "damaged": False,
        "thumb_asset": _preview_asset(clips),
    }


def project_list_metadata(project_id, data):
    """Reuse parsed list metadata until a project's serialized data changes."""
    raw = data or "{}"
    key = (int(project_id), hash(raw), len(raw))
    with _lock:
        cached = _cache.get(key)
        if cached is not None:
            _cache.move_to_end(key)
            return cached.copy()

    try:
        metadata = _parse(raw)
    except (TypeError, ValueError):
        metadata = {"aspect": None, "clips": 0, "damaged": True, "thumb_asset": None}

    with _lock:
        for old_key in [item for item in _cache if item[0] == key[0] and item != key]:
            del _cache[old_key]
        _cache[key] = metadata
        _cache.move_to_end(key)
        while len(_cache) > _CACHE_LIMIT:
            _cache.popitem(last=False)
    return metadata.copy()
