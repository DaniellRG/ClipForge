"""Detección de personas/rostros, quién habla y trayectoria de cámara virtual (OpenCV, sin descargas extra)."""
import json
from pathlib import Path
from .config import THUMBS

HZ = 4  # muestras por segundo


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
    cas = cv2.CascadeClassifier(str(Path(__file__).parent / "models" / "haarcascade_frontalface_default.xml"))
    if cas.empty():
        raise RuntimeError("No pude cargar el detector de rostros (backend/app/models).")
    fw, fh = cap.get(3), cap.get(4)
    sc = 480 / fw

    def small(f):
        return cv2.cvtColor(cv2.resize(f, (480, int(fh * sc))), cv2.COLOR_BGR2GRAY)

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

    persons, n = [], int((end_s - start_s) * HZ)
    for i in range(n):
        t = start_s + i / HZ
        f, g = grab(t)
        if g is None:
            break
        _, g2 = grab(t + 0.12)
        H, W = g.shape
        used = set()
        for (x, y, w, h) in cas.detectMultiScale(g, 1.1, 6, minSize=(28, 28)):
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
    data = {"persons": out, "n": n}
    return data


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
    cam, moving, keys = seq[0], False, []
    for i in range(n):
        d = seq[i] - cam
        if not moving and abs(d) > 0.06:
            moving = True
        if moving:
            cam += d * 0.4
            if abs(seq[i] - cam) < 0.02:
                moving = False
        keys.append((i / HZ, cam))
    keys[-1] = (dur_s, keys[-1][1])
    slim = [keys[0]] + [keys[i] for i in range(1, len(keys) - 1) if not (keys[i - 1][1] == keys[i][1] == keys[i + 1][1])] + [keys[-1]]
    return slim[:: 2] + [slim[-1]] if len(slim) > 90 else slim


def x_expr(keys, W, cw):
    pts = [(t, max(0, min(W - cw, c * W - cw / 2))) for t, c in keys]
    e = f"{pts[-1][1]:.1f}"
    for (t0, x0), (t1, x1) in reversed(list(zip(pts, pts[1:]))):
        if t1 <= t0:
            continue
        seg = f"{x0:.1f}" if abs(x1 - x0) < 0.5 else f"{x0:.1f}+({x1 - x0:.1f})*(t-{t0:.2f})/{t1 - t0:.2f}"
        e = f"if(lt(t,{t1:.2f}),{seg},{e})"
    return e
