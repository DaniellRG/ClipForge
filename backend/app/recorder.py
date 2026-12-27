"""Native screen recording (Windows): FFmpeg capture, system audio over loopback, global hotkey and its API.

FFmpeg records to a crash-safe .mkv; on stop it is remuxed to .mp4 and added to the media library.
"""
import importlib.util
import json
import logging
import re
import socket
import subprocess
import sys
import threading
import time
import uuid
import warnings
from functools import lru_cache

from flask import Blueprint, jsonify, request

from . import ingest, recorder_win
from .config import IMPORTS, STORAGE, TEMP
from .ffmpeg_utils import NOWIN, ffbin, run_ffmpeg

log = logging.getLogger(__name__)

DEFAULT_SETTINGS = {"monitor": 0, "resolution": "native", "fps": 30, "mic": None, "system_audio": True,
                    "encoder": "auto", "hotkey": "Ctrl+Alt+R"}
RESOLUTIONS = (2160, 1440, 1080, 720)
FPS = (30, 60, 120)
ENCODERS = {"h264_nvenc": "NVIDIA (NVENC)", "h264_amf": "AMD (AMF)", "h264_qsv": "Intel (Quick Sync)",
            "libx264": "CPU (x264)"}    # preference order for "auto"
_ENCODER_ARGS = {
    "h264_nvenc": ["-preset", "p4", "-rc", "vbr", "-cq", "23", "-b:v", "0"],
    "h264_amf": ["-quality", "quality", "-rc", "cqp", "-qp_i", "22", "-qp_p", "24"],
    "h264_qsv": ["-preset", "faster", "-global_quality", "23"],
    "libx264": ["-preset", "veryfast", "-crf", "21"],
}
WINDOWS_ONLY = "La grabación nativa solo está disponible en Windows."
START_GRACE_S = 2.0     # FFmpeg exiting within this window counts as "that capture method does not work"
START_MIN_S = 0.6       # earliest moment a growing file is accepted as proof that it is recording
STOP_WAIT_S = 3.0       # how long a stop request waits for the import before answering "stopping"

_popen = subprocess.Popen
_settings_lock = threading.Lock()


class RecorderError(Exception):
    def __init__(self, message, code=400):
        super().__init__(message)
        self.code = code


# ---------------- command ----------------
def build_ffmpeg_cmd(ffmpeg, settings, monitor, out, *, source, encoder, audio_port=None, mic=None):
    fps = str(settings["fps"])
    target = settings["resolution"]
    scale = [f"scale=-2:{target}:flags=bicubic"] if target != "native" and target < monitor["height"] else []
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-nostats"]
    if source == "ddagrab":
        cmd += ["-f", "lavfi", "-i", f"ddagrab=output_idx={monitor['index']}:framerate={fps}:draw_mouse=1"]
        filters = ["hwdownload", "format=bgra", *scale, "format=yuv420p"]
    else:
        cmd += ["-f", "gdigrab", "-framerate", fps, "-offset_x", str(monitor["x"]), "-offset_y", str(monitor["y"]),
                "-video_size", f"{monitor['width']}x{monitor['height']}", "-draw_mouse", "1", "-i", "desktop"]
        filters = [*scale, "format=yuv420p"]
    audio_inputs = 0
    if audio_port:
        # Timestamps come from the sample count (the sender fills silence in real time). Wall clock stamps are not
        # used: FFmpeg does not zero them for a raw TCP input and their jitter chops the sound with gaps.
        cmd += ["-f", "f32le", "-ar", "48000", "-ac", "2", "-i", f"tcp://127.0.0.1:{audio_port}?listen=1"]
        audio_inputs += 1
    if mic:
        cmd += ["-f", "dshow", "-rtbufsize", "64M", "-i", f"audio={mic}"]
        audio_inputs += 1
    if audio_inputs == 2:
        cmd += ["-filter_complex", "[1:a]aresample=async=1[a0];[2:a]aresample=async=1[a1];"
                                   "[a0][a1]amix=inputs=2:duration=longest:normalize=0[a]"]
    cmd += ["-map", "0:v:0"]
    if audio_inputs == 2:
        cmd += ["-map", "[a]"]
    elif audio_inputs == 1:
        cmd += ["-map", "1:a:0", "-af", "aresample=async=1"]
    else:
        cmd += ["-an"]
    cmd += ["-vf", ",".join(filters), "-r", fps, "-c:v", encoder, *_ENCODER_ARGS[encoder],
            "-g", str(int(fps) * 2)]
    if audio_inputs:
        cmd += ["-c:a", "aac", "-b:a", "160k"]
    return cmd + ["-flush_packets", "1", "-f", "matroska", str(out)]


def parse_dshow_audio(stderr):
    """Microphone names from `ffmpeg -list_devices true -f dshow -i dummy` (both listing formats)."""
    devices, section = [], None
    for line in stderr.splitlines():
        header = re.search(r"DirectShow (audio|video) devices", line)
        if header:
            section = header.group(1)
            continue
        if "Alternative name" in line:
            continue
        match = re.search(r'\]\s+"(.+)"(?:\s+\(([^)]*)\))?\s*$', line)
        if match and (match.group(2) or section or "").startswith("audio"):
            devices.append(match.group(1))
    return devices


# ---------------- what this machine can do ----------------
def ffmpeg_path():
    return ffbin("ffmpeg")


def _ffmpeg_output(*args, timeout=15):
    path = ffmpeg_path()
    if not path:
        return None
    try:
        return subprocess.run([path, "-hide_banner", *args], capture_output=True, timeout=timeout,
                              creationflags=NOWIN)
    except (OSError, subprocess.TimeoutExpired):
        return None


@lru_cache(maxsize=None)
def _features(path):
    def has(flag, name):
        done = _ffmpeg_output(flag)
        return bool(done and re.search(rf"\s{name}\s", done.stdout.decode("utf-8", "replace")))

    return {"ddagrab": has("-filters", "ddagrab"), "gdigrab": has("-devices", "gdigrab")}


def features():
    return _features(ffmpeg_path())


def is_supported():
    return sys.platform == "win32" and bool(ffmpeg_path()) and any(features().values())


def list_monitors():
    return recorder_win.list_monitors()


def list_mics():
    done = _ffmpeg_output("-list_devices", "true", "-f", "dshow", "-i", "dummy")
    return parse_dshow_audio(done.stderr.decode("utf-8", "replace")) if done else []


@lru_cache(maxsize=None)
def _probe_encoders(path):
    """Encoders listed by FFmpeg are not necessarily usable (no GPU, old driver), so encode a tiny clip."""
    working = []
    for encoder in ENCODERS:
        done = _ffmpeg_output("-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=640x360:r=30:d=0.2",
                              "-pix_fmt", "yuv420p", "-c:v", encoder, "-f", "null", "-")
        if done and done.returncode == 0:
            working.append(encoder)
    return tuple(working)


def available_encoders():
    return list(_probe_encoders(ffmpeg_path()))


def system_audio_available():
    return sys.platform == "win32" and importlib.util.find_spec("soundcard") is not None


# ---------------- settings ----------------
def settings_path():
    return STORAGE / "recorder.json"


def _clean(key, value, monitors=None):
    """One validated setting, or RecorderError with a Spanish message."""
    whole = isinstance(value, int) and not isinstance(value, bool)
    if key == "monitor" and whole and value >= 0 and (not monitors or value < len(monitors)):
        return value
    if key == "resolution" and (value == "native" or (whole and value in RESOLUTIONS)):
        return value
    if key == "fps" and whole and value in FPS:
        return value
    if key == "mic" and (value is None or (isinstance(value, str) and 0 < len(value.strip()) <= 256)):
        return value
    if key == "system_audio" and isinstance(value, bool):
        return value
    if key == "encoder" and isinstance(value, str) and (value == "auto" or value in ENCODERS):
        return value
    if key == "hotkey":
        try:
            return recorder_win.parse_hotkey(value)[2]
        except ValueError as e:
            raise RecorderError(str(e))
    labels = {"monitor": "La pantalla elegida no existe.", "resolution": "Resolución no válida.",
              "fps": "Los FPS deben ser 30, 60 o 120.", "mic": "Micrófono no válido.",
              "system_audio": "El audio del sistema debe ser sí o no.", "encoder": "Codificador no válido."}
    raise RecorderError(labels.get(key, f"Opción desconocida: {key}"))


def validate_settings(patch, base, monitors=None):
    if not isinstance(patch, dict):
        raise RecorderError("El cuerpo debe ser un objeto JSON.")
    return {**base, **{key: _clean(key, value, monitors) for key, value in patch.items()}}


def load_settings():
    settings = dict(DEFAULT_SETTINGS)
    try:
        saved = json.loads(settings_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return settings
    for key, value in saved.items() if isinstance(saved, dict) else ():
        if key in settings:
            try:
                settings[key] = _clean(key, value)
            except RecorderError:
                pass
    return settings


def save_settings(patch, monitors=None):
    """Returns (previous, new) settings."""
    with _settings_lock:
        previous = load_settings()
        settings = validate_settings(patch, previous, monitors)
        stored = dict(settings)
        if "hotkey" not in patch and not _user_chose_hotkey():
            stored.pop("hotkey")     # still automatic: the first free default combo is picked at registration
        path = settings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".tmp")
        partial.write_text(json.dumps(stored, ensure_ascii=False), encoding="utf-8")
        partial.replace(path)
        return previous, settings


# ---------------- system audio ----------------
class SystemAudio:
    """Sends what the default speaker plays to FFmpeg as raw float32 stereo 48 kHz over loopback TCP."""

    def __init__(self):
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._ok = False
        self._thread = None

    def start(self, port):
        """True when the loopback device opened; the samples start flowing once FFmpeg listens on `port`."""
        self._thread = threading.Thread(target=self._run, args=(port,), name="clipforge-loopback", daemon=True)
        self._thread.start()
        self._ready.wait(5)
        ok = self._ok
        if not ok:
            self.stop()          # a device that opens late is stopped too, so FFmpeg is never left waiting
        return ok and not self._stop.is_set()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)

    def _run(self, port):
        import ctypes

        ole32, initialized = ctypes.WinDLL("ole32"), False
        try:
            # Import first: soundcard initializes COM itself and raises if this thread already did.
            import soundcard

            initialized = ole32.CoInitializeEx(None, 0) >= 0    # WASAPI needs COM on this very thread
            warnings.filterwarnings("ignore", message="data discontinuity")   # harmless, printed per chunk
            speaker = soundcard.default_speaker()
            loopback = soundcard.get_microphone(speaker.id, include_loopback=True)
            with loopback.recorder(samplerate=48000, channels=2, blocksize=4800) as stream:
                self._ok = True
                self._ready.set()
                connection = self._connect(port)
                if connection is None:
                    return
                with connection:
                    stream.flush()
                    while not self._stop.is_set():
                        connection.sendall(stream.record(numframes=960).astype("<f4").tobytes())
        except OSError:
            pass    # FFmpeg closed the connection
        except Exception:
            log.warning("system audio capture failed", exc_info=True)
        finally:
            self._ready.set()
            if initialized:
                ole32.CoUninitialize()

    def _connect(self, port):
        while not self._stop.is_set():
            try:
                connection = socket.create_connection(("127.0.0.1", port), timeout=0.1)
                connection.settimeout(None)
                return connection
            except OSError:
                time.sleep(0.02)
        return None


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def make_indicator(monitor):
    return recorder_win.Indicator(monitor)


def play_sound(kind):
    recorder_win.play_tone(kind, TEMP / "recorder-sounds")


def _quietly(fn, *args):
    """The overlay and the tones are confirmations: a failure there must never affect the recording."""
    try:
        return fn(*args)
    except Exception:
        log.warning("recorder indicator failed", exc_info=True)
        return None


def _last_line(path):
    try:
        lines = [line.strip() for line in path.read_text(encoding="utf-8", errors="replace").splitlines()]
    except OSError:
        return ""
    return next((line for line in reversed(lines) if line), "")[-300:]


def _size(path):
    try:
        return path.stat().st_size
    except OSError:
        return 0


# ---------------- state machine ----------------
class _Session:
    def __init__(self, proc, mkv, logfile, audio, started):
        self.proc, self.mkv, self.logfile, self.audio, self.started = proc, mkv, logfile, audio, started
        self.ended = None
        self.indicator = None


class Recorder:
    """One recording at a time. States: idle, starting, recording, stopping, error."""

    def __init__(self):
        self._lock = threading.RLock()
        self._idle = threading.Event()
        self._idle.set()
        self.state, self.error, self.last = "idle", None, None
        self._session = None
        self._indicator = None

    def status(self):
        with self._lock:
            session = self._session
            elapsed, size = 0.0, 0
            if session:
                elapsed = round((session.ended or time.monotonic()) - session.started, 1)
                size = _size(session.mkv)
            return {"state": self.state, "elapsed": elapsed, "size_bytes": size, "error": self.error,
                    "last": dict(self.last) if self.last else None}

    def wait_idle(self, timeout=None):
        return self._idle.wait(timeout)

    def start(self, overrides=None):
        if not is_supported():
            raise RecorderError(WINDOWS_ONLY if sys.platform != "win32"
                                else "No se encontró un FFmpeg capaz de grabar la pantalla.")
        with self._lock:
            if self.state == "stopping":
                raise RecorderError("Todavía se está guardando la grabación anterior.", 409)
            if self.state in ("starting", "recording"):
                raise RecorderError("Ya hay una grabación en curso.", 409)
            monitors = list_monitors()
            if not monitors:
                raise RecorderError("No se encontró ninguna pantalla para grabar.", 500)
            settings = validate_settings(overrides or {}, load_settings(), monitors)
            if settings["monitor"] >= len(monitors):
                settings["monitor"] = 0      # the saved monitor was unplugged
            self.state, self.error = "starting", None
            self._idle.clear()
        if self._indicator:
            _quietly(self._indicator.close)
            self._indicator = None
        monitor = monitors[settings["monitor"]]
        try:
            session = self._launch(settings, monitor)
        except Exception as e:
            error = e if isinstance(e, RecorderError) else RecorderError(f"No se pudo iniciar la grabación: {e}", 500)
            with self._lock:
                self.state, self.error = "error", str(error)
                self._idle.set()
            raise error
        session.indicator = self._indicator = _quietly(make_indicator, monitor)
        with self._lock:
            self._session = session
            self.state = "recording"
        _quietly(play_sound, "start")
        threading.Thread(target=self._watch, args=(session,), name="clipforge-recorder", daemon=True).start()

    def _launch(self, settings, monitor):
        encoders = available_encoders()
        encoder = settings["encoder"]
        if encoder == "auto":
            encoder = next((e for e in ENCODERS if e in encoders), None)
        if encoder not in encoders:
            raise RecorderError("Ese codificador no funciona en este equipo. Elegí \"Automático\".")
        folder = TEMP / "recordings"
        folder.mkdir(parents=True, exist_ok=True)
        base = f"recording_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        mkv, logfile = folder / f"{base}.mkv", folder / f"{base}.log"
        detail = ""
        for source, present in features().items():    # ddagrab first, then gdigrab
            if not present:
                continue
            audio, port = None, None
            if settings["system_audio"]:
                port = _free_port()
                audio = SystemAudio()
                if not audio.start(port):
                    audio, port = None, None    # keep recording without system audio
            cmd = build_ffmpeg_cmd(ffmpeg_path(), settings, monitor, mkv, source=source, encoder=encoder,
                                   audio_port=port, mic=settings["mic"])
            try:
                with open(logfile, "wb") as errors:
                    started = time.monotonic()
                    proc = _popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=errors,
                                  creationflags=NOWIN)
                if self._survives(proc, mkv, started):
                    return _Session(proc, mkv, logfile, audio, started)
            except BaseException:
                if audio:
                    audio.stop()
                raise
            if audio:
                audio.stop()
            detail = _last_line(logfile)
            mkv.unlink(missing_ok=True)
        raise RecorderError("No se pudo iniciar la grabación" + (f": {detail}" if detail else "."), 500)

    @staticmethod
    def _survives(proc, mkv, started):
        while (elapsed := time.monotonic() - started) < START_GRACE_S:
            if proc.poll() is not None:
                return False
            if elapsed >= START_MIN_S and _size(mkv):
                break
            time.sleep(0.02)
        return proc.poll() is None

    def stop(self):
        with self._lock:
            if self.state != "recording":
                raise RecorderError("No hay ninguna grabación en curso.", 409)
            self.state = "stopping"
            session = self._session
        worker = threading.Thread(target=self._finish, args=(session,), name="clipforge-recorder-save")
        worker.start()
        worker.join(STOP_WAIT_S)

    def toggle(self):
        """Hotkey action. Failures are kept in status.error and shown on the overlay."""
        try:
            if self.state == "recording":
                self.stop()
            elif self.state in ("idle", "error"):
                self.start()
        except RecorderError as e:
            if e.code != 409:
                self.error = str(e)
                monitors = _quietly(list_monitors)
                if monitors:
                    self._indicator = _quietly(make_indicator, monitors[0])
                    if self._indicator:
                        _quietly(self._indicator.failed)

    def shutdown(self):
        """Save a running recording before the app exits (one still starting is let start, then stopped)."""
        deadline = time.monotonic() + 15
        while self.state == "starting" and time.monotonic() < deadline:
            time.sleep(0.05)
        try:
            self.stop()
        except RecorderError:
            pass
        self.wait_idle(120)

    def _watch(self, session):
        session.proc.wait()
        with self._lock:
            if self._session is not session or self.state != "recording":
                return
            self.state = "stopping"
        self._finish(session, crashed=True)

    def _finish(self, session, crashed=False):
        error, mp4 = None, IMPORTS / f"{session.mkv.stem}.mp4"
        try:
            if not crashed:
                self._quit(session.proc)
            session.ended = time.monotonic()
            if session.audio:
                session.audio.stop()
            _quietly(play_sound, "stop")
            if session.indicator:
                _quietly(session.indicator.saving)
            if not _size(session.mkv):
                raise RuntimeError(_last_line(session.logfile) or "no se grabó ningún dato")
            IMPORTS.mkdir(parents=True, exist_ok=True)
            run_ffmpeg(["-i", str(session.mkv), "-map", "0", "-c", "copy", "-movflags", "+faststart", str(mp4)])
            name = f"Grabación {time.strftime('%Y-%m-%d %H-%M-%S')}"
            asset = ingest.register_asset(name, mp4, "upload", None, lambda *_: None)
            with self._lock:
                seq = self.last["seq"] + 1 if self.last else 1
                self.last = {"seq": seq, "asset_id": asset["asset_id"], "name": name}
            if crashed:
                error = "La grabación se cortó: " + (_last_line(session.logfile) or "FFmpeg se cerró solo.")
            # the asset is in the library now: a locked temp file must not make it look failed
            _quietly(session.mkv.unlink, True)
            _quietly(session.logfile.unlink, True)
            if session.indicator:
                _quietly(session.indicator.saved)
        except Exception as e:
            log.warning("could not save the recording", exc_info=True)
            mp4.unlink(missing_ok=True)
            error = f"No se pudo guardar la grabación ({e})."
            if _size(session.mkv):
                error += f" El archivo quedó en {session.mkv}"
            if session.indicator:
                _quietly(session.indicator.failed)
        finally:
            with self._lock:
                self.error = error
                self.state = "error" if error else "idle"
                self._session = None
                self._idle.set()     # under the lock: a start right after must not see this late set

    @staticmethod
    def _quit(proc):
        """"q" on stdin lets FFmpeg close the file properly; force it only if it does not answer."""
        try:
            proc.stdin.write(b"q")
            proc.stdin.flush()
        except (OSError, ValueError):
            pass
        for force in (proc.terminate, proc.kill, None):
            try:
                proc.wait(timeout=10)
                return
            except subprocess.TimeoutExpired:
                if force:
                    force()


RECORDER = Recorder()


# ---------------- hotkey ----------------
_listener = None
# Tried in order while the user has not chosen a hotkey: GPU overlays and other apps often own the first ones.
DEFAULT_HOTKEYS = ("Ctrl+Alt+R", "Ctrl+Shift+F9", "Ctrl+Alt+F9", "Ctrl+Shift+R", "Ctrl+Alt+G")
_effective_hotkey = None


def _user_chose_hotkey():
    try:
        saved = json.loads(settings_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(saved, dict) and "hotkey" in saved


def apply_hotkey():
    """Register the saved hotkey; without a user choice, the first default combo no other app owns."""
    global _effective_hotkey
    if not _listener:
        return
    chosen = load_settings()["hotkey"]
    candidates = [chosen] if _user_chose_hotkey() else [chosen, *(h for h in DEFAULT_HOTKEYS if h != chosen)]
    for combo in candidates:
        if _listener.set(combo)[0]:
            _effective_hotkey = combo
            return
    _effective_hotkey = None
    if len(candidates) > 1:
        _listener.set(chosen)        # report the error for the default, not for the last fallback


def effective_settings():
    settings = load_settings()
    if _effective_hotkey and not _user_chose_hotkey():
        settings["hotkey"] = _effective_hotkey
    return settings


def _autostart_allowed():
    return sys.platform == "win32" and "pytest" not in sys.modules   # tests never grab a real global shortcut


def start_hotkey():
    """Called when the app starts (desktop window or local server)."""
    global _listener
    if _listener or not _autostart_allowed():
        return
    try:
        _listener = recorder_win.HotkeyListener(
            lambda: threading.Thread(target=RECORDER.toggle, name="clipforge-hotkey-action").start())
        apply_hotkey()
    except Exception:
        log.warning("global hotkey unavailable", exc_info=True)


def shutdown():
    global _listener
    if _listener:
        _listener.stop()
        _listener = None
    RECORDER.shutdown()


def _hotkey_state():
    return {"hotkey_ok": bool(_listener and _listener.ok), "hotkey_error": _listener.error if _listener else None}


# ---------------- API (behind the app-wide local-origin guard) ----------------
bp = Blueprint("recorder", __name__, url_prefix="/api/record")


@bp.errorhandler(RecorderError)
def _recorder_error(e):
    return jsonify({"error": str(e)}), e.code


def _body():
    body = request.get_json(silent=True)
    if body is None and not request.data:
        return {}
    if not isinstance(body, dict):
        raise RecorderError("El cuerpo debe ser un objeto JSON.")
    return body


@bp.get("/options")
def options():
    supported = is_supported()
    keys = ("index", "name", "width", "height", "primary")
    encoders = ["auto", *available_encoders()] if supported else []
    return jsonify({
        "supported": supported,
        "platform": {"win32": "windows", "darwin": "macos"}.get(sys.platform, sys.platform),
        "monitors": [{k: m[k] for k in keys} for m in list_monitors()] if supported else [],
        "mics": list_mics() if supported else [],
        "system_audio": supported and system_audio_available(),
        "encoders": [{"id": e, "label": ENCODERS.get(e, "Automático")} for e in encoders],
        "settings": effective_settings(),
        **_hotkey_state(),
    })


@bp.post("/settings")
def settings_update():
    patch = _body()
    previous, settings = save_settings(patch, list_monitors() if is_supported() else None)
    if _listener and ("hotkey" in patch or not _listener.ok):
        apply_hotkey()
    return jsonify({"settings": effective_settings(), **_hotkey_state()})


@bp.post("/start")
def start():
    RECORDER.start(_body())
    return jsonify({"ok": True, "status": RECORDER.status()})


@bp.post("/stop")
def stop():
    RECORDER.stop()
    return jsonify({"ok": True, "status": RECORDER.status()})


@bp.get("/status")
def status():
    return jsonify(RECORDER.status())


def register(app):
    if bp.name not in app.blueprints:
        app.register_blueprint(bp)
