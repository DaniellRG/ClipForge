"""Local beat detection: FFmpeg decodes the audio to mono PCM, numpy finds onsets, tempo and beat times.

No extra dependency and no network. Pipeline: spectral-flux onset envelope -> tempo by autocorrelation (60-200 BPM)
-> beats by dynamic programming (each beat should fall on an onset and about one period after the previous one)."""
import json
import numpy as np

from .ffmpeg_utils import require_tool, run_capture

SR = 22050              # analysis sample rate
N_FFT = 1024
HOP = 512               # ~23 ms per envelope frame
FPS = SR / HOP
MAX_SECONDS = 1800      # analyse at most the first 30 minutes
BPM_MIN, BPM_MAX = 60.0, 200.0
MAG_FLOOR = 0.02         # spectral magnitude treated as silence (~-80 dB of a full-scale bin): keeps 16-bit noise from looking like onsets
MIN_ONSET = 5.0          # 99th-percentile raw flux below which nothing is struck (a held tone ~0.3, quiet clicks ~hundreds)
MIN_CONFIDENCE = 0.12   # autocorrelation score below which there is no clear rhythm (clicks score ~0.6, a steady tone ~0.08)
CACHE_VERSION = 2       # 2: steady tones no longer give beats


def decode_mono(path, seconds=MAX_SECONDS):
    """Mono float32 samples at SR. Raises RuntimeError when FFmpeg cannot read the audio."""
    cmd = [require_tool("ffmpeg"), "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(SR), "-t", str(seconds), "-f", "f32le", "-"]
    p = run_capture(cmd, text=False)
    if p.returncode != 0:
        raise RuntimeError("No pude leer el audio de ese medio.")
    return np.frombuffer(p.stdout, dtype="<f4").astype(np.float32)


def onset_envelope(y):
    """Half-wave rectified spectral flux of the log-compressed magnitude spectrogram, centred on each frame."""
    if len(y) < N_FFT:
        return np.zeros(0, dtype=np.float32)
    y = np.pad(y, (N_FFT // 2, N_FFT // 2), mode="reflect")
    n_frames = 1 + (len(y) - N_FFT) // HOP
    window = np.hanning(N_FFT).astype(np.float32)
    out, prev, block = [], None, 1500
    for a in range(0, n_frames, block):
        b = min(n_frames, a + block)
        idx = (np.arange(a, b)[:, None] * HOP) + np.arange(N_FFT)[None, :]
        mag = np.abs(np.fft.rfft(y[idx] * window, axis=1)).astype(np.float32)[:, :256]   # up to ~5.5 kHz
        logmag = np.log1p(100.0 * np.maximum(0.0, mag - MAG_FLOOR))
        ref = logmag if prev is None else np.vstack([prev, logmag])
        diff = np.maximum(0.0, np.diff(ref, axis=0)).sum(axis=1)
        out.append(diff if prev is not None else np.concatenate([[0.0], diff]))
        prev = logmag[-1:]
    return np.concatenate(out).astype(np.float32)


def _normalise(env):
    if len(env) == 0:
        return env
    width = max(3, int(FPS * 0.8))
    mean = np.convolve(env, np.ones(width) / width, mode="same")
    out = np.maximum(0.0, env - mean)
    peak = out.max()
    return out / peak if peak > 0 else out


def estimate_tempo(env):
    """BPM by autocorrelation of the envelope, scored at the first lags with a mild preference for 120 BPM."""
    n = len(env)
    if n < FPS * 3 or env.max() <= 0:
        return None
    size = 1 << (2 * n - 1).bit_length()
    spec = np.fft.rfft(env - env.mean(), size)
    ac = np.fft.irfft(spec * np.conj(spec))[:n]
    if ac[0] <= 0:
        return None
    ac = ac / ac[0]
    lags = np.arange(n)
    bpms = np.arange(BPM_MIN, BPM_MAX + 0.001, 0.25)
    scores = np.zeros(len(bpms))
    for i, bpm in enumerate(bpms):
        period = 60.0 / bpm * FPS
        ks = [k for k in (1, 2, 3, 4) if k * period < n - 1]
        if ks:
            scores[i] = np.mean([np.interp(k * period, lags, ac) for k in ks])
    prior = np.exp(-0.5 * (np.log2(bpms / 120.0) / 1.0) ** 2)
    best = int(np.argmax(scores * prior))
    if scores[best] < MIN_CONFIDENCE:
        return None
    return float(bpms[best])


def track_beats(env, bpm, tightness=100.0):
    """Beat frames by dynamic programming (Ellis 2007): maximise onset strength minus a penalty for deviating from the period."""
    period = 60.0 / bpm * FPS
    n = len(env)
    score, back = env.astype(np.float64).copy(), np.full(n, -1, dtype=np.int64)
    lo, hi = int(round(period / 2)), int(round(period * 2))
    window = np.arange(-hi, -lo + 1)
    penalty = -tightness * np.log(-window / period) ** 2
    for t in range(n):
        cand = t + window
        valid = cand >= 0
        if valid.any():
            c = cand[valid]
            vals = score[c] + penalty[valid]
            j = int(np.argmax(vals))
            if vals[j] > 0:
                score[t] += vals[j]
                back[t] = c[j]
    tail = max(0, n - int(period))
    last = tail + int(np.argmax(score[tail:]))
    frames = []
    while last >= 0:
        frames.append(last)
        last = back[last]
    frames.reverse()
    # drop leading beats that sit on silence rather than on an onset
    floor = 0.1 * env.max()
    while frames and env[max(0, frames[0] - 1):frames[0] + 2].max() < floor:
        frames.pop(0)
    while frames and env[max(0, frames[-1] - 1):frames[-1] + 2].max() < floor:
        frames.pop()
    return frames


def detect(y):
    """{bpm, beats} for mono samples at SR; bpm is None and beats empty when there is no usable rhythm."""
    raw = onset_envelope(y)
    # normalising would blow a held tone's faint ripple up to full-size "onsets"; require real attacks first
    if len(raw) == 0 or np.percentile(raw, 99) < MIN_ONSET:
        return {"bpm": None, "beats": []}
    env = _normalise(raw)
    bpm = estimate_tempo(env)
    if not bpm:
        return {"bpm": None, "beats": []}
    frames = track_beats(env, bpm)
    return {"bpm": round(bpm, 1), "beats": [round(f * HOP / SR, 3) for f in frames]}


def detect_file(path, upd=None):
    if upd:
        upd(10, "Leyendo el audio…")
    y = decode_mono(path)
    if upd:
        upd(40, "Buscando los pulsos…")
    return detect(y)


def cache_file(cache_dir, aid, path):
    """Cache entry keyed by asset id and the file's size and modification time (no DB migration)."""
    from pathlib import Path
    st = Path(path).stat()
    return Path(cache_dir) / "beats" / f"{int(aid)}_{st.st_mtime_ns}_{st.st_size}_v{CACHE_VERSION}.json"


def beats_cached(cache_dir, aid, path, upd=None):
    f = cache_file(cache_dir, aid, path)
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    res = detect_file(path, upd)
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(res), encoding="utf-8")
    except OSError:
        pass
    return res
