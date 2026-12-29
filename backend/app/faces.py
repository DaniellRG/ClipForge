"""Detección de personas/rostros, quién habla y trayectoria de cámara virtual (OpenCV, sin descargas extra)."""
import json
from pathlib import Path
from .config import THUMBS

HZ = 4  # muestras por segundo
MODELS = Path(__file__).parent / "models"
YUNET_MODEL = MODELS / "face_detection_yunet_2023mar.onnx"
CUT_CORREL = 0.5   # same shot-change test as tracking.py


FIX_MSG = ("Tu OpenCV es una versión incompatible (hace falta la 4.x, no la 5). Cerrá run.bat, ejecutá "
           "fix-opencv.bat (instala la versión correcta en 1 minuto) y volvé a abrir run.bat.")


def load_cv2():
    """Importa OpenCV y verifica que funcione (a veces queda roto al mezclar opencv-python y -headless)."""
    try:
        import cv2
    except ImportError:
        raise RuntimeError("Falta OpenCV. Ejecutá fix-opencv.bat.")
    except Exception as e:
        raise RuntimeError(FIX_MSG + f" ({e})")
    if not hasattr(cv2, "CascadeClassifier") or not hasattr(cv2, "VideoCapture"):
        raise RuntimeError(FIX_MSG + f" (versión instalada: {getattr(cv2, '__version__', '?')})")
    return cv2


def opencv_ok():
    try:
        load_cv2()
        return True
    except Exception:
        return False


def analyze(video_path, start_s, end_s, cid, upd=None):
    cv2 = load_cv2()
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError("No pude abrir el video para detectar rostros.")
    fw, fh = cap.get(3), cap.get(4)
    sc = 480 / fw
    size = (480, int(fh * sc))
    detect = _face_detector(cv2, size)

    def small(f):
        return cv2.cvtColor(cv2.resize(f, size), cv2.COLOR_BGR2GRAY)

    def seek_grab(sec):
        cap.set(cv2.CAP_PROP_POS_MSEC, sec * 1000)
        ok, f = cap.read()
        if not ok:
            return None, None
        return f, small(f)

    grab = seek_grab

    # Samples only move forward, so seek once and decode in order: a seek per sample re-decodes from the last
    # keyframe every time (42 s for a 60 s clip in the 2026-12 benchmark).
    fps = cap.get(5) or 0
    if fps > 0:
        cap.set(cv2.CAP_PROP_POS_MSEC, start_s * 1000)
        last = {"t": None, "frame": None}

        def grab(sec):          # first decoded frame at or after `sec`
            # Each frame's own timestamp places it: phone and screen recordings have a variable frame rate, so
            # counting frames at the nominal fps would drift. The nominal rate only fills in a missing timestamp.
            while last["t"] is None or last["t"] < sec - 1e-6:
                if not cap.grab():
                    return None, None
                t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
                prev = last["t"]
                if prev is not None and t <= prev:
                    t = prev + 1 / fps
                last.update(t=t, frame=None)
            if last["frame"] is None:
                ok, f = cap.retrieve()
                if not ok:
                    return None, None
                last["frame"] = (f, small(f))
            return last["frame"]

    persons, n, cuts, prev_hist = [], int((end_s - start_s) * HZ), set(), None
    for i in range(n):
        t = start_s + i / HZ
        f, g = grab(t)
        if g is None:
            break
        c = cv2.resize(f, size)
        hist = cv2.calcHist([cv2.resize(g, (96, 54))], [0], None, [32], [0, 256])
        hist = cv2.normalize(hist, hist).flatten()
        if prev_hist is not None and cv2.compareHist(prev_hist, hist, cv2.HISTCMP_CORREL) < CUT_CORREL:
            cuts.add(i)
        prev_hist = hist
        _, g2 = grab(t + 0.12)
        H, W = g.shape
        used = set()
        for (x, y, w, h) in detect(c, g):
            cx, cy = (x + w / 2) / W, (y + h / 2) / H
            best, bd = None, 0.15
            for k, p in enumerate(persons):
                d = abs(p["last"] - cx)
                if k not in used and d < bd:
                    best, bd = k, d
            if best is None:
                persons.append({"last": cx, "s": []}); best = len(persons) - 1
            used.add(best)
            persons[best]["last"] = cx
            talk = 0.0
            if g2 is not None:
                ya, xa = int(y + h * .55), int(x + w * .2)
                a, b = g[ya:y + h, xa:int(x + w * .8)], g2[ya:y + h, xa:int(x + w * .8)]
                if a.size:
                    talk = float(abs(a.astype("int16") - b.astype("int16")).mean())
            persons[best]["s"].append([i, round(cx, 4), round(cy, 4), round(w / W, 4), round(talk, 2)])
        if upd and i % 8 == 0:
            upd(100 * i / max(1, n), "Detectando personas…")
    persons = [p for p in persons if len(p["s"]) >= max(3, n * 0.12)]
    persons.sort(key=lambda p: sum(s[1] for s in p["s"]) / len(p["s"]))
    out = []
    for k, p in enumerate(persons):
        s = p["s"]
        out.append({"id": k, "cx": sum(a[1] for a in s) / len(s), "cy": sum(a[2] for a in s) / len(s),
                    "fw": sum(a[3] for a in s) / len(s), "talk": sum(a[4] for a in s), "s": s})
    tot = sum(p["talk"] for p in out) or 1
    for p in out:
        p["pct"] = round(100 * p["talk"] / tot)
    # imagen con las personas numeradas (para elegir)
    f, _ = seek_grab(start_s + (end_s - start_s) / 2)
    if f is not None:
        sc2 = 640 / fw; img = cv2.resize(f, (640, int(fh * sc2)))
        for p in out:
            s = min(p["s"], key=lambda a: abs(a[0] - n / 2))
            x1, y1 = int((s[1] - s[3] / 2) * 640), int((s[2] - s[3]) * img.shape[0])
            x2, y2 = int((s[1] + s[3] / 2) * 640), int((s[2] + s[3] * .7) * img.shape[0])
            cv2.rectangle(img, (x1, y1), (x2, y2), (126, 77, 255), 3)
            cv2.putText(img, str(p["id"] + 1), (x1 + 6, y1 + 34), cv2.FONT_HERSHEY_DUPLEX, 1.2, (255, 255, 255), 2)
        cv2.imwrite(str(THUMBS / f"faces_{cid}.jpg"), img)
    cap.release()
    data = {"persons": out, "n": n, "cuts": sorted(cuts)}
    return data


def _face_detector(cv2, size):
    """detect(color, gray) -> [(x, y, w, h)]. YuNet (bundled, MIT) finds profiles, small faces and several people;
    the older Haar cascade, which only sees frontal faces, is the fallback."""
    if hasattr(cv2, "FaceDetectorYN") and YUNET_MODEL.is_file():
        try:
            yn = cv2.FaceDetectorYN.create(str(YUNET_MODEL), "", size, 0.6, 0.3, 50)

            def detect(color, gray):
                if color is None:
                    return []
                _, found = yn.detect(color)
                return [] if found is None else [tuple(int(round(v)) for v in r[:4]) for r in found if r[2] >= 12]
            return detect
        except Exception:
            pass
    cas = cv2.CascadeClassifier(str(MODELS / "haarcascade_frontalface_default.xml"))
    if cas.empty():
        raise RuntimeError("No pude cargar el detector de rostros (backend/app/models).")
    return lambda color, gray: cas.detectMultiScale(gray, 1.1, 6, minSize=(28, 28))


def _pos(p, n):
    """Posición x de la persona en cada muestra (rellena huecos con la última conocida)."""
    d = {s[0]: s[1] for s in p["s"]}
    last, out = p["cx"], []
    for i in range(n):
        last = d.get(i, last)
        out.append(last)
    return out


def speakers(persons, n):
    talk = []
    for p in persons:
        d = {s[0]: s[4] for s in p["s"]}
        raw = [d.get(i, 0) for i in range(n)]
        talk.append([sum(raw[max(0, i - 2):i + 3]) for i in range(n)])
    cur, last_switch, out = max(range(len(persons)), key=lambda k: sum(talk[k][:8])), -99, []
    for i in range(n):
        best = max(range(len(persons)), key=lambda k: talk[k][i])
        if best != cur and talk[best][i] > 1.4 * talk[cur][i] + 0.5 and i - last_switch >= 6:
            cur, last_switch = best, i
        out.append(cur)
    return out


def keyframes(data, layout, who, dur_s):
    """Cámara virtual: sigue al hablante (o a una persona fija) con zona muerta y movimientos suaves."""
    persons = data["persons"]
    n = int(dur_s * HZ) + 1
    pos = [_pos(p, n) for p in persons]
    spk = [min(who, len(persons) - 1)] * n if layout == "person" else speakers(persons, n)
    seq = [pos[spk[i]][i] for i in range(n)]
    from .tracking import camera_keys      # tracking imports this module
    # A scene cut is a jump, not a slow pan across the cut.
    slim = camera_keys(seq, set(data.get("cuts") or []), HZ, dur_s)
    if len(slim) <= 90:
        return slim
    keep = {k for k in range(1, len(slim)) if slim[k][0] - slim[k - 1][0] <= 0.05}   # both keys of a jump
    keep |= {k - 1 for k in keep}
    return [k for i, k in enumerate(slim) if i % 2 == 0 or i in keep or i == len(slim) - 1]


def x_expr(keys, W, cw):
    pts = [(t, max(0, min(W - cw, c * W - cw / 2))) for t, c in keys]
    e = f"{pts[-1][1]:.1f}"
    for (t0, x0), (t1, x1) in reversed(list(zip(pts, pts[1:]))):
        if t1 <= t0:
            continue
        seg = f"{x0:.1f}" if abs(x1 - x0) < 0.5 else f"{x0:.1f}+({x1 - x0:.1f})*(t-{t0:.2f})/{t1 - t0:.2f}"
        e = f"if(lt(t,{t1:.2f}),{seg},{e})"
    return e
