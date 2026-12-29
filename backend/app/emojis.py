"""Emojis over captions: a colour Noto Emoji PNG above the phrase that names it.

libass draws emoji glyphs in one colour (and not at all with bitmap emoji fonts on Linux), so the export
overlays the same PNGs the preview shows. The word list lives in static/emoji/emoji.json, shared with
static/js/emojis.js; tests/snapshots/emoji_vectors.json pins that both pick the same emoji."""
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

DIR = Path(__file__).resolve().parent / "static" / "emoji"
SIZE_EM = 1.6          # emoji height, in caption font sizes
GAP_EM = 0.1           # space between the emoji and the top of the caption text, in font sizes
LINE_EM = 1.0          # libass line height, in font sizes: its \\fs is ascent + descent, not the em
CHAR_EM = (0.45, 0.55) # libass glyph width for mixed case / UPPER CASE (measured 0.42 / 0.46-0.52), a little wide so a guess never overlaps
WRAP_W = 0.88          # libass wraps captions at this share of the frame width (subs_ass margins)
MIN_GAP_S = 2.0        # at most one emoji every this many seconds, so they never crowd the screen
PREFIX_LEN = 5         # list words this long match as a prefix ("increible" -> "increibles"); shorter ones exactly


def _norm(word):
    s = unicodedata.normalize("NFD", word.lower())
    return "".join(ch for ch in s if unicodedata.category(ch) != "Mn")


@lru_cache(maxsize=1)
def load():
    """[(code, [words])] in priority order."""
    data = json.loads((DIR / "emoji.json").read_text(encoding="utf-8"))
    return [(code, [_norm(w) for w in words]) for code, words in data["emoji"]]


def png(code):
    return DIR / f"{code}.png"


def pick(text):
    """The emoji code for a phrase, or None."""
    toks = [_norm(t) for t in re.findall(r"[^\W\d_]+", text or "")]
    if not toks:
        return None
    for code, words in load():
        for w in words:
            if any(t == w or (len(w) >= PREFIX_LEN and t.startswith(w)) for t in toks):
                return code
    return None


def lines(text, fs, W, upper=False):
    """How many lines libass wraps a caption into: greedy by words at WRAP_W of the frame width."""
    cw, limit, n, cur = fs * CHAR_EM[1 if upper else 0], W * WRAP_W, 1, 0.0
    for w in text.split():
        width = len(w) * cw
        if cur and cur + cw + width > limit:
            n, cur = n + 1, width
        else:
            cur = cur + cw + width if cur else width
    return n


def plan(proj, W, H, dur):
    """Emoji overlays of a project: [{code, start, end, x, y, size}] in pixels and timeline seconds."""
    cs = proj.get("captionStyle") or {}
    tracks = {t["id"]: t for t in proj.get("tracks", [])}
    caps = sorted((c for c in proj.get("clips", []) if c.get("type") == "caption"), key=lambda c: c["start"])
    out, last = [], None
    for c in caps:
        tr = tracks.get(c.get("track"))
        st = {**cs, **(c.get("style") or {})}
        if not tr or tr.get("hidden") or not st.get("emoji"):
            continue
        s0, e0 = float(c["start"]), min(float(c["start"]) + float(c["dur"]), dur)
        if e0 <= s0 or (last is not None and s0 - last < MIN_GAP_S):
            continue
        text = " ".join(w[0] for w in (c.get("caption") or {}).get("words") or [])
        code = pick(text)
        if not code or not png(code).is_file():
            continue
        fs = max(10, int(H * float(st.get("size", .045)) * float(c.get("scale", 1))))
        size = round(fs * SIZE_EM)
        px, py = W * float(c.get("x", .5)), H * float(c.get("y", .5))
        top = py - lines(text, fs, W, bool(st.get("upper"))) * LINE_EM * fs / 2   # the caption is centred on py
        out.append({"code": code, "start": s0, "end": e0, "size": size,
                    "x": round(px - size / 2), "y": round(top - fs * GAP_EM - size)})
        last = s0
    return out
