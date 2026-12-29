"""Follow one subject the user marked (a game character, a person seen from behind…) through a clip.

The user draws a rectangle on one frame. Frames are sampled HZ times per second and the subject is tracked
forward and backward from that frame with OpenCV's VitTrack (bundled ONNX model, Apache-2.0), or the MIL
tracker when the model is missing. At a scene cut the tracker is not trusted: the subject is searched again by
its look. In a shot where it never shows up, the camera goes to where the motion is. The result is the same
horizontal camera path the face reframe produces (`clip.keys`), with a jump at every cut instead of a slow pan.
"""
from pathlib import Path

from .faces import load_cv2

HZ = 8
WORK_W = 480
MODELS = Path(__file__).parent / "models"
VIT_MODEL = MODELS / "object_tracking_vittrack_2023sep.onnx"
CUT_CORREL = 0.5        # colour histograms of consecutive samples less alike than this = a new shot
VIT_MIN_SCORE = 0.3     # VitTrack confidence below this = subject lost
MATCH_MIN = 0.55        # template match needed to say "found it again"
DEAD_ZONE, EASE, SETTLE = 0.06, 0.4, 0.02
MAX_SUBJECTS = 6
SWITCH_GAP = 6          # samples before the camera may switch to another talker   # same feel as the face reframe


def _new_tracker(cv2):
    """(tracker, reports_score)."""
    if hasattr(cv2, "TrackerVit") and Path(VIT_MODEL).is_file():
        try:
            params = cv2.TrackerVit_Params()
            params.net = str(VIT_MODEL)
            return cv2.TrackerVit.create(params), True
        except Exception:
            pass
    return cv2.TrackerMIL.create(), False


def _read_samples(cv2, video_path, start_s, end_s, upd):
    """Downscaled frames at start + i/HZ, JPEG-compressed in memory (a 60 s clip is about 12 MB)."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError("No pude abrir el video para seguir al sujeto.")
    fw, fh = cap.get(3) or 1, cap.get(4) or 1
    size = (WORK_W, max(2, int(round(fh * WORK_W / fw))))
    fps = cap.get(5) or 0
    n = max(1, int((end_s - start_s) * HZ) + 1)
    out, hists = [], []
    cap.set(cv2.CAP_PROP_POS_MSEC, start_s * 1000)
    t_last, frame = None, None
    for i in range(n):
        want = start_s + i / HZ
        if fps > 0:
            # Decode in order and place each frame by its own timestamp (variable frame rate safe, one seek).
            eof = False
            while t_last is None or t_last < want - 1e-6:
                if not cap.grab():
                    eof = True
                    break
                t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
                t_last = t if t_last is None or t > t_last else t_last + 1 / fps
                frame = None
            if eof:
                break
            if frame is None:
                ok, f = cap.retrieve()
                if not ok:
                    break
                frame = f
            f = frame
        else:
            cap.set(cv2.CAP_PROP_POS_MSEC, want * 1000)
            ok, f = cap.read()
            if not ok:
                break
        small = cv2.resize(f, size, interpolation=cv2.INTER_AREA)
        out.append(cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 90])[1])
        hists.append(_hist(cv2, cv2.resize(small, (96, 54), interpolation=cv2.INTER_AREA)))
        if upd and i % 16 == 0:
            upd(35 * i / n, "Leyendo el video…")
    cap.release()
    if not out:
        raise RuntimeError("No pude leer cuadros de este tramo del video.")
    return out, size, hists


def _hist(cv2, img):
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    h = cv2.calcHist([hsv], [0, 1], None, [16, 8], [0, 180, 0, 256])
    return cv2.normalize(h, h).flatten()


def _cuts(cv2, hs):
    """Indexes i where sample i starts a new shot (from each sample's colour histogram)."""
    return {i for i in range(1, len(hs)) if cv2.compareHist(hs[i - 1], hs[i], cv2.HISTCMP_CORREL) < CUT_CORREL}


class _Look:
    """What the subject looks like: a grey template and a colour histogram, plus the latest confident view."""

    def __init__(self, cv2, img, box):
        self.cv2 = cv2
        self.views = [self._crop(img, box)]

    def _crop(self, img, box):
        x, y, w, h = (int(round(v)) for v in box)
        c = img[max(0, y):y + h, max(0, x):x + w]
        return self.cv2.cvtColor(c, self.cv2.COLOR_BGR2GRAY), _hist(self.cv2, c)

    def refresh(self, img, box):
        crop = self._crop(img, box)
        if crop[0].size:
            self.views = self.views[:1] + [crop]

    def match(self, gray, box):
        """How much the crop at `box` looks like this subject (template score at that exact size)."""
        x, y, w, h = (int(round(v)) for v in box)
        c = gray[max(0, y):y + h, max(0, x):x + w]
        if c.shape[0] < 8 or c.shape[1] < 8:
            return -1.0
        best = -1.0
        for tpl, _ in self.views:
            if tpl.size:
                r = self.cv2.matchTemplate(c, self.cv2.resize(tpl, (c.shape[1], c.shape[0])), self.cv2.TM_CCOEFF_NORMED)
                best = max(best, float(r.max()))
        return best

    def find(self, img, size_hint, others=()):
        """Best box for the subject in this frame, or None. A peak another marked subject matches better is skipped."""
        cv2 = self.cv2
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        H, W = gray.shape
        best = (MATCH_MIN, None)
        for tpl, hist in self.views:
            th, tw = tpl.shape
            if not th or not tw:
                continue
            for s in (0.7, 0.85, 1.0, 1.2, 1.45):
                w, h = int(tw * s), int(th * s)
                if w < 8 or h < 8 or w >= W or h >= H:
                    continue
                res = cv2.matchTemplate(gray, cv2.resize(tpl, (w, h)), cv2.TM_CCOEFF_NORMED)
                for _ in range(3):
                    _, score, _, (x, y) = cv2.minMaxLoc(res)
                    if score <= best[0]:
                        break
                    cand = img[y:y + h, x:x + w]
                    if (cv2.compareHist(hist, _hist(cv2, cand), cv2.HISTCMP_CORREL) >= 0.2
                            and not any(o.match(gray, (x, y, w, h)) > score for o in others)):
                        best = (score, (x, y, w, h))
                        break
                    res[max(0, y - h // 2):y + h // 2 + 1, max(0, x - w // 2):x + w // 2 + 1] = -1
        return best[1]


def _track(cv2, frames, order, i0, box0, cuts, look, progress, others=()):
    """Boxes (fractions of the frame) for the samples in `order`, starting next to i0; None where it was not found."""
    decode = lambda i: cv2.imdecode(frames[i], cv2.IMREAD_COLOR)
    tracker, scored = _new_tracker(cv2)
    tracker.init(decode(i0), tuple(int(v) for v in box0))
    alive, prev, last_box, out = True, i0, box0, {}
    for n, i in enumerate(order):
        img = decode(i)
        H, W = img.shape[:2]
        cut = max(prev, i) in cuts
        box = None
        if alive and not cut:
            ok, b = tracker.update(img)
            score = tracker.getTrackingScore() if scored else 1.0
            if ok and score >= VIT_MIN_SCORE and b[2] > 2 and b[3] > 2 and 0 <= b[0] + b[2] / 2 <= W:
                box = b
                if n % HZ == 0:
                    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
                    if others and max(o.match(g, b) for o in others) > look.match(g, b):
                        box = None          # drifted onto another marked subject
                    elif scored and score >= 0.6:
                        look.refresh(img, b)
        if box is None:
            box = look.find(img, last_box, others)
            if box is not None:
                tracker, scored = _new_tracker(cv2)
                tracker.init(img, tuple(int(v) for v in box))
                alive = True
            else:
                alive = False
        if box is not None:
            last_box = box
            out[i] = (box[0] / W, box[1] / H, box[2] / W, box[3] / H)
        else:
            out[i] = None
        prev = i
        progress()
    return out


def _motion_x(cv2, frames, idx):
    """Horizontal centre of what moves between consecutive samples of one shot, or None when nothing moves."""
    xs = []
    prev = None
    for i in idx:
        g = cv2.GaussianBlur(cv2.cvtColor(cv2.imdecode(frames[i], cv2.IMREAD_COLOR), cv2.COLOR_BGR2GRAY), (9, 9), 0)
        if prev is not None:
            d = cv2.absdiff(g, prev)
            _, m = cv2.threshold(d, 18, 255, cv2.THRESH_BINARY)
            mo = cv2.moments(m, binaryImage=True)
            if mo["m00"] > 0.002 * m.size:
                xs.append(mo["m10"] / mo["m00"] / m.shape[1])
            else:
                xs.append(None)
        prev = g
    xs = [xs[0] if xs else None] + xs
    return xs


def _fill(cv2, frames, xs, cuts):
    """One camera target per sample: hold the last sighting inside a shot; shots without the subject follow motion."""
    n = len(xs)
    bounds = [0] + sorted(cuts) + [n]
    seq = [0.5] * n
    for a, b in zip(bounds, bounds[1:]):
        shot = list(range(a, b))
        seen = [i for i in shot if xs[i] is not None]
        if seen:
            last = xs[seen[0]]
            for i in shot:
                last = xs[i] if xs[i] is not None else last
                seq[i] = last
            continue
        mx = _motion_x(cv2, frames, shot)
        known = [v for v in mx if v is not None]
        last = known[0] if known else 0.5
        for k, i in enumerate(shot):
            last = mx[k] if mx[k] is not None else last
            seq[i] = last
    return seq


def camera_keys(seq, cuts, hz, dur_s):
    """[(t, x)] relative to the clip start: dead zone and easing inside a shot, an instant jump at each cut."""
    keys, cam, moving = [], seq[0], False
    for i, target in enumerate(seq):
        t = i / hz
        if i in cuts:
            if keys:
                keys.append((max(keys[-1][0], t - 0.01), cam))
            cam, moving = target, False
        else:
            d = target - cam
            if not moving and abs(d) > DEAD_ZONE:
                moving = True
            if moving:
                cam += d * EASE
                if abs(target - cam) < SETTLE:
                    moving = False
        keys.append((round(t, 3), round(cam, 4)))
    keys.append((round(dur_s, 3), keys[-1][1]))
    slim = [keys[0]]
    for a, b, c in zip(keys, keys[1:], keys[2:]):
        if not (a[1] == b[1] == c[1]):
            slim.append(b)
    slim.append(keys[-1])
    return slim


def _talk(cv2, prev, cur, box):
    """How much one small part of a subject's box moves while the rest stays put (a mouth, a gesture).

    The box is split 3x3: talking moves one cell, while walking or a camera pan moves them all alike,
    so the score is the busiest cell minus the typical one."""
    H, W = cur.shape
    x, y, w, h = box
    # Clamp to the frame: a subject at the edge has a box partly outside it, and an empty crop makes absdiff None.
    x0, x1 = max(0, int(x * W)), min(W, int((x + w) * W))
    y0, y1 = max(0, int(y * H)), min(H, int((y + h) * H))
    if x1 - x0 < 6 or y1 - y0 < 6:
        return 0.0
    d = cv2.absdiff(cur[y0:y1, x0:x1], prev[y0:y1, x0:x1])
    hh, ww = d.shape
    cells = sorted(float(d[r * hh // 3:(r + 1) * hh // 3, c * ww // 3:(c + 1) * ww // 3].mean())
                   for r in range(3) for c in range(3))
    return max(0.0, cells[-1] - cells[4])


def _choose(cv2, frames, boxes, cuts):
    """The camera target per sample: the x of the marked subject on screen, preferring the one talking.

    boxes[k][i] is subject k's box at sample i, or None. Returns xs (None where nobody marked is visible)."""
    n = len(frames)
    if len(boxes) == 1:
        return [None if b is None else b[0] + b[2] / 2 for b in boxes[0]]
    gray = [None] * n
    talk = [[0.0] * n for _ in boxes]
    for i in range(n):
        if not any(bx[i] for bx in boxes):
            continue
        gray[i] = cv2.cvtColor(cv2.imdecode(frames[i], cv2.IMREAD_COLOR), cv2.COLOR_BGR2GRAY)
        j = i - 1 if i > 0 and i not in cuts else i + 1
        if 0 <= j < n and (j + 1 if j > i else i) not in cuts:
            if gray[j] is None:
                gray[j] = cv2.cvtColor(cv2.imdecode(frames[j], cv2.IMREAD_COLOR), cv2.COLOR_BGR2GRAY)
            for k, bx in enumerate(boxes):
                if bx[i]:
                    talk[k][i] = _talk(cv2, gray[j], gray[i], bx[i])
    xs = [None] * n
    bounds = [0] + sorted(cuts) + [n]
    for a, b in zip(bounds, bounds[1:]):
        shot = range(a, b)
        seen = [k for k, bx in enumerate(boxes) if any(bx[i] for i in shot)]
        if not seen:
            continue
        area = {k: sum(boxes[k][i][2] * boxes[k][i][3] for i in shot if boxes[k][i]) for k in seen}
        cur = max(seen, key=lambda k: (sum(talk[k][i] for i in shot), area[k]))
        level = {k: 0.0 for k in seen}
        since = SWITCH_GAP
        for i in shot:
            for k in seen:
                level[k] += (talk[k][i] - level[k]) * 0.35
            vis = [k for k in seen if boxes[k][i]]
            since += 1
            if vis and cur not in vis:
                cur, since = max(vis, key=lambda k: (level[k], area[k])), 0
            elif vis and since >= SWITCH_GAP:
                rival = max(vis, key=lambda k: level[k])
                if rival != cur and level[rival] >= 1.4 * level[cur] + 0.5:
                    cur, since = rival, 0
            bx = boxes[cur][i]
            if bx:
                xs[i] = bx[0] + bx[2] / 2
    return xs


def follow_many(video_path, start_s, end_s, subjects, upd=None):
    """Follow several marked subjects ([{t, box}], box = [x, y, w, h] fractions) through the clip.

    In every shot the camera follows the marked subject on screen; with two on screen, the one talking.
    Returns {"keys": [(t, x)] relative to start_s, "found_pct", "cuts", "subjects": [{"found_pct"}]}."""
    cv2 = load_cv2()
    frames, (W, H), hists = _read_samples(cv2, video_path, start_s, end_s, upd)
    n = len(frames)
    cuts = _cuts(cv2, hists)
    marks = []
    for s in subjects:
        i0 = min(n - 1, max(0, int(round((s["t"] - start_s) * HZ))))
        b = s["box"]
        bx = (b[0] * W, b[1] * H, max(4.0, b[2] * W), max(4.0, b[3] * H))
        marks.append((i0, bx, _Look(cv2, cv2.imdecode(frames[i0], cv2.IMREAD_COLOR), bx)))
    done, total = [0], max(1, n * len(marks))

    def progress():
        done[0] += 1
        if upd and done[0] % 8 == 0:
            upd(35 + 60 * done[0] / total, "Siguiendo al sujeto…")

    boxes = []
    for k, (i0, bx, look) in enumerate(marks):
        others = [m[2] for j, m in enumerate(marks) if j != k]
        seq = [None] * n
        seq[i0] = (bx[0] / W, bx[1] / H, bx[2] / W, bx[3] / H)
        # Backward too: a cut at sample k separates k-1 and k, so _track checks max(previous, current) both ways.
        for order in (list(range(i0 + 1, n)), list(range(i0 - 1, -1, -1))):
            for i, b in _track(cv2, frames, order, i0, bx, cuts, look, progress, others).items():
                seq[i] = b
        boxes.append(seq)
    xs = _choose(cv2, frames, boxes, cuts)
    found = sum(1 for x in xs if x is not None)
    seq = _fill(cv2, frames, xs, cuts)
    pct = lambda c: round(100 * c / n)
    return {"keys": camera_keys(seq, cuts, HZ, end_s - start_s), "found_pct": pct(found), "cuts": len(cuts),
            "subjects": [{"found_pct": pct(sum(1 for b in bx if b))} for bx in boxes]}


def follow(video_path, start_s, end_s, t0, box, upd=None):
    """Track the one subject inside `box` ([x, y, w, h], fractions of the frame) seen at source time t0."""
    r = follow_many(video_path, start_s, end_s, [{"t": t0, "box": box}], upd)
    return {"keys": r["keys"], "found_pct": r["found_pct"], "cuts": r["cuts"]}
