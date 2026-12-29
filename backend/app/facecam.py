"""Find a streamer's webcam box: a still rectangle with a face over a game that keeps moving.

The face detector says where the streamer is; the box edges come from the average of the sampled frames, where the
moving game blurs away and the overlay's still frame stays sharp. No box is reported for a video that is all camera."""
import numpy as np

from .ffmpeg_utils import check_ffmpeg_result, require_tool, run_capture

SAMPLES = 10          # frames looked at, spread over the range
WIDTH = 640           # frames are analysed at this width
MIN_SHARE = 0.4       # the face must be in the same place in at least this share of the frames
MAX_FACE_W = 0.3      # a face wider than this share of the frame is a camera video, not a facecam
SAME_PLACE = 0.06     # face centres closer than this share of the width are the same face
EDGE_GAIN = 3.0       # a box edge is a line this many times stronger than the median line around it


def _same_face(faces, W):
    """The face that stays in one place: (x, y, w, h) median, or None."""
    every = [f for fr in faces for f in fr]
    best = []
    for f in every:
        cx, cy = f[0] + f[2] / 2, f[1] + f[3] / 2
        near = [g for g in every if abs(g[0] + g[2] / 2 - cx) <= SAME_PLACE * W and abs(g[1] + g[3] / 2 - cy) <= SAME_PLACE * W]
        if len(near) > len(best):
            best = near
    frames_with = sum(1 for fr in faces if any(g in best for g in fr))
    if not best or frames_with < MIN_SHARE * len(faces):
        return None
    return tuple(float(np.median([g[i] for g in best])) for i in range(4))


def _edge(profile, lo, hi, toward_low):
    """Index of the strongest line in profile[lo:hi], or None when nothing stands out; ties go to the outer one."""
    lo, hi = max(0, int(lo)), min(len(profile), int(hi))
    if hi - lo < 3:
        return None
    seg = profile[lo:hi]
    i = int(np.argmax(seg[::-1]) if not toward_low else np.argmax(seg))
    i = hi - 1 - i if not toward_low else lo + i
    return i if profile[i] >= EDGE_GAIN * max(float(np.median(seg)), 1e-3) else None


def locate(frames, faces):
    """frames: BGR uint8 arrays of one size; faces: per frame [(x, y, w, h)]. Returns the box as frame fractions, or None."""
    if not frames:
        return None
    H, W = frames[0].shape[:2]
    face = _same_face(faces, W)
    if face is None or face[2] > MAX_FACE_W * W:
        return None
    fx, fy, fw, fh = face
    mean = np.mean([f.astype(np.float32).mean(axis=2) for f in frames], axis=0)
    gx = np.abs(np.diff(mean, axis=1))          # vertical lines
    gy = np.abs(np.diff(mean, axis=0))          # horizontal lines
    r0, r1 = int(max(0, fy - fh)), int(min(H, fy + 2 * fh))
    c0, c1 = int(max(0, fx - fw)), int(min(W, fx + 2 * fw))
    cols = gx[r0:r1].mean(axis=0)
    rows = gy[:, c0:c1].mean(axis=1)
    left = _edge(cols, fx - 4 * fw, fx, toward_low=False)
    right = _edge(cols, fx + fw, fx + 5 * fw, toward_low=True)
    top = _edge(rows, fy - 3 * fh, fy, toward_low=False)
    bottom = _edge(rows, fy + fh, fy + 4 * fh, toward_low=True)
    # No line on a side: the box reaches a little past the face (a facecam shows the shoulders too)
    x0 = left if left is not None else fx - 1.2 * fw
    x1 = right + 1 if right is not None else fx + 2.2 * fw
    y0 = top if top is not None else fy - .8 * fh
    y1 = bottom + 1 if bottom is not None else fy + 2.5 * fh
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    return {"x": round(x0 / W, 4), "y": round(y0 / H, 4), "w": round((x1 - x0) / W, 4), "h": round((y1 - y0) / H, 4)}


def find(path, start, end, w, h):
    """Sample the range, detect faces and locate the facecam. Returns the box as frame fractions, or None."""
    from .faces import _face_detector, load_cv2
    cv2 = load_cv2()
    fh = max(2, int(round(WIDTH * h / max(1, w) / 2)) * 2)
    dur = max(.5, end - start)
    size = WIDTH * fh * 3
    frames = []
    for i in range(SAMPLES):   # one fast seek per sample: decoding the whole range is slow on long streams
        t = start + dur * (i + .5) / SAMPLES
        p = run_capture([require_tool("ffmpeg"), "-v", "error", "-ss", f"{t:.3f}", "-i", path, "-an", "-frames:v", "1",
                         "-vf", f"scale={WIDTH}:{fh}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], text=False)
        check_ffmpeg_result(p, "buscar la cámara")
        if len(p.stdout) >= size:
            frames.append(np.frombuffer(p.stdout[:size], np.uint8).reshape(fh, WIDTH, 3))
    detect = _face_detector(cv2, (WIDTH, fh))
    faces = [[tuple(int(v) for v in r) for r in detect(f, cv2.cvtColor(f, cv2.COLOR_BGR2GRAY))] for f in frames]
    return locate(frames, faces)
