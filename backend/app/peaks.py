"""Strong moments of a clip's audio (a shout, a laugh, a hit): where the auto zoom punches in.

Loudness is measured in 50 ms windows; a moment is a run of windows clearly louder than the clip's own
typical level, so a loud clip and a quiet clip both get their real peaks and steady sound gets none."""
import numpy as np

from .ai import decode_audio

SR = 16000
WIN = SR // 20                 # 50 ms
ABOVE_DB = 9.0                 # this much louder than the clip's median level
FLOOR_DB = -30.0               # and never quieter than this (dBFS)
MIN_GAP_S = 2.0                # two zooms closer than this feel like shaking
PER_SECONDS = 4.0              # default limit: one moment per this many seconds


def _levels_db(x):
    n = len(x) // WIN
    if n == 0:
        return np.zeros(0)
    rms = np.sqrt(np.mean(x[:n * WIN].reshape(n, WIN).astype(np.float64) ** 2, axis=1))
    return 20 * np.log10(np.maximum(rms, 1e-6))


def strong_moments(path, start, end, max_count=None):
    """Source times (seconds) of the strongest moments between `start` and `end`, in order."""
    span = max(0.0, float(end) - float(start))
    if span <= 0:
        return []
    db = _levels_db(decode_audio(path, start=float(start), seconds=span))
    if not len(db):
        return []
    limit = max_count if max_count is not None else max(1, min(30, int(span // PER_SECONDS)))
    thr = max(FLOOR_DB, float(np.median(db)) + ABOVE_DB)
    hot = db >= thr
    events = []                                    # (peak dB, centre time) of each loud run
    i = 0
    while i < len(db):
        if not hot[i]:
            i += 1
            continue
        j = i
        while j + 1 < len(db) and hot[j + 1]:
            j += 1
        events.append((float(db[i:j + 1].max()), (i + j + 1) / 2 * WIN / SR))
        i = j + 1
    chosen = []
    for level, t in sorted(events, reverse=True):
        if len(chosen) >= limit:
            break
        if all(abs(t - c) >= MIN_GAP_S for c in chosen):
            chosen.append(t)
    return [round(float(start) + t, 2) for t in sorted(chosen)]
