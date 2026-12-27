"""Native screen recorder: command shapes, settings, state machine and routes. No real capture, no network."""
import json
import sys
import time
import types
import io
import threading
from pathlib import Path

import pytest

from app import main, recorder, recorder_win

MONITOR = {"index": 0, "name": r"\\.\DISPLAY1", "x": 0, "y": 0, "width": 1920, "height": 1080, "primary": True}
SECOND = {"index": 1, "name": r"\\.\DISPLAY2", "x": 1920, "y": -10, "width": 2560, "height": 1440, "primary": False}


def cmd(source="ddagrab", encoder="libx264", audio_port=None, mic=None, monitor=MONITOR, **settings):
    merged = {**recorder.DEFAULT_SETTINGS, **settings}
    return recorder.build_ffmpeg_cmd("ffmpeg", merged, monitor, "out.mkv", source=source, encoder=encoder,
                                     audio_port=audio_port, mic=mic)


def after(args, flag):
    return args[args.index(flag) + 1]


def inputs(args):
    return [args[i + 1] for i, a in enumerate(args) if a == "-i"]


# ---------------- command shapes ----------------
def test_ddagrab_native_has_no_scale():
    args = cmd(fps=60)
    assert inputs(args) == ["ddagrab=output_idx=0:framerate=60:draw_mouse=1"]
    assert after(args, "-vf") == "hwdownload,format=bgra,format=yuv420p"
    assert after(args, "-r") == "60"
    assert args[-1] == "out.mkv"
    assert "-an" in args


@pytest.mark.parametrize("resolution,scaled", [(720, True), (1080, False), (2160, False)])
def test_scale_only_when_lower_than_the_monitor(resolution, scaled):
    vf = after(cmd(resolution=resolution), "-vf")
    assert ("scale=" in vf) is scaled
    if scaled:
        assert vf == f"hwdownload,format=bgra,scale=-2:{resolution}:flags=bicubic,format=yuv420p"


def test_gdigrab_uses_the_monitor_rectangle():
    args = cmd(source="gdigrab", monitor=SECOND, fps=120, resolution=1080)
    assert inputs(args) == ["desktop"]
    assert (after(args, "-f"), after(args, "-framerate")) == ("gdigrab", "120")
    assert (after(args, "-offset_x"), after(args, "-offset_y"), after(args, "-video_size")) == ("1920", "-10", "2560x1440")
    assert after(args, "-vf") == "scale=-2:1080:flags=bicubic,format=yuv420p"


@pytest.mark.parametrize("encoder,flag,value", [("libx264", "-crf", "21"), ("h264_nvenc", "-cq", "23"),
                                                ("h264_amf", "-rc", "cqp"), ("h264_qsv", "-global_quality", "23")])
def test_encoder_arguments(encoder, flag, value):
    args = cmd(encoder=encoder)
    assert after(args, "-c:v") == encoder
    assert after(args, flag) == value


def test_system_audio_comes_over_local_tcp():
    args = cmd(audio_port=50123)
    assert inputs(args)[1] == "tcp://127.0.0.1:50123?listen=1"
    joined = " ".join(args)
    assert "-f f32le -ar 48000 -ac 2 -i tcp://" in joined
    assert "-use_wallclock_as_timestamps" not in args      # real capture: it breaks the audio timeline
    assert after(args, "-af") == "aresample=async=1"
    assert (after(args, "-c:a"), after(args, "-b:a")) == ("aac", "160k")
    assert "-an" not in args
    assert "-thread_queue_size" not in args     # FFmpeg 9 rejects it as an input option


def test_microphone_only_uses_dshow():
    args = cmd(mic="Micrófono (YU8)")
    assert inputs(args)[1] == "audio=Micrófono (YU8)"
    assert "dshow" in args and "-filter_complex" not in args
    assert after(args, "-af") == "aresample=async=1"


def test_system_and_microphone_are_mixed():
    args = cmd(audio_port=50123, mic="Mic")
    assert inputs(args)[1:] == ["tcp://127.0.0.1:50123?listen=1", "audio=Mic"]
    graph = after(args, "-filter_complex")
    assert "amix=inputs=2" in graph and graph.count("aresample=async=1") == 2
    assert [args[i + 1] for i, a in enumerate(args) if a == "-map"] == ["0:v:0", "[a]"]


# ---------------- parsing ----------------
DSHOW = '''[in#0 @ 0000021fc2655640] "OBS Virtual Camera" (none)
[in#0 @ 0000021fc2655640]   Alternative name "@device_sw_{860BB310}\\{A3FCE0F5}"
[in#0 @ 0000021fc2655640] "Integrated Camera" (video)
[in#0 @ 0000021fc2655640] "Micrófono (YU8)" (audio)
[in#0 @ 0000021fc2655640]   Alternative name "@device_cm_{33D9A762}\\wave_{3BD33DC4}"
[in#0 @ 0000021fc2655640] "Micrófono (AB13X USB Audio)" (audio)
Error opening input file dummy.
'''
DSHOW_OLD = '''[dshow @ 01] DirectShow video devices (some may be both video and audio devices)
[dshow @ 01]  "Cam"
[dshow @ 01] DirectShow audio devices
[dshow @ 01]  "Microphone (Realtek)"
[dshow @ 01]     Alternative name "@device_cm_x"
'''


def test_dshow_audio_devices_are_parsed():
    assert recorder.parse_dshow_audio(DSHOW) == ["Micrófono (YU8)", "Micrófono (AB13X USB Audio)"]
    assert recorder.parse_dshow_audio(DSHOW_OLD) == ["Microphone (Realtek)"]
    assert recorder.parse_dshow_audio("") == []


@pytest.mark.parametrize("text,mods,vk,canonical", [
    ("Ctrl+Alt+R", 0x2 | 0x1, ord("R"), "Ctrl+Alt+R"),
    ("shift+ctrl+f9", 0x2 | 0x4, 0x78, "Ctrl+Shift+F9"),
    ("Alt+F10", 0x1, 0x79, "Alt+F10"),
    ("Win+5", 0x8, ord("5"), "Win+5"),
    ("F24", 0, 0x87, "F24"),
])
def test_hotkeys_parse(text, mods, vk, canonical):
    assert recorder_win.parse_hotkey(text) == (mods, vk, canonical)


@pytest.mark.parametrize("text", ["", "Ctrl", "Ctrl+Alt", "R", "Ctrl+F25", "Ctrl+Ctrl+R", "Ctrl+R+T", "Hyper+R",
                                  "Ctrl+Ñ", None, 5])
def test_invalid_hotkeys_are_rejected(text):
    with pytest.raises(ValueError):
        recorder_win.parse_hotkey(text)


# ---------------- fakes ----------------
class FakeProc:
    def __init__(self, args, dies=False, stderr=None):
        self.args = args
        self.returncode = None
        self.written = b""
        self._done = threading.Event()
        proc = self

        class Stdin(io.RawIOBase):
            def write(self, data):
                proc.written += data
                if b"q" in data:
                    proc.finish(0)
                return len(data)

            def flush(self):
                pass

        self.stdin = Stdin()
        if stderr is not None:
            stderr.write(b"some noise\nCould not open capture\n" if dies else b"")
            stderr.flush()
        if dies:
            self.finish(1)
        else:
            Path(args[-1]).write_bytes(b"x" * 2048)

    def finish(self, code):
        self.returncode = code
        self._done.set()

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        if not self._done.wait(timeout):
            import subprocess
            raise subprocess.TimeoutExpired("ffmpeg", timeout)
        return self.returncode

    def terminate(self):
        self.finish(1)

    kill = terminate


class Env:
    def __init__(self):
        self.procs = []
        self.registered = []
        self.remuxed = []
        self.events = []
        self.dies = lambda args: False


@pytest.fixture
def env(monkeypatch):
    env = Env()

    def popen(args, **kwargs):
        proc = FakeProc(args, dies=env.dies(args), stderr=kwargs.get("stderr"))
        env.procs.append(proc)
        return proc

    def remux(args, **_):
        env.remuxed.append(args)
        Path(args[-1]).write_bytes(b"mp4")

    def register(name, src, source_type, url, upd):
        env.registered.append((name, Path(src), source_type))
        return {"asset_id": 40 + len(env.registered)}

    class Indicator:
        def __init__(self, monitor):
            env.events.append("overlay")

        def saving(self):
            pass

        def saved(self):
            env.events.append("saved")

        def failed(self):
            env.events.append("failed")

        def close(self):
            env.events.append("closed")

    class NoAudio:
        def start(self, port):
            return False

        def stop(self):
            pass

    monkeypatch.setattr(recorder, "_popen", popen)
    monkeypatch.setattr(recorder, "run_ffmpeg", remux)
    monkeypatch.setattr(recorder.ingest, "register_asset", register)
    monkeypatch.setattr(recorder, "is_supported", lambda: True)
    monkeypatch.setattr(recorder, "features", lambda: {"ddagrab": True, "gdigrab": True})
    monkeypatch.setattr(recorder, "list_monitors", lambda: [dict(MONITOR), dict(SECOND)])
    monkeypatch.setattr(recorder, "list_mics", lambda: ["Mic A"])
    monkeypatch.setattr(recorder, "available_encoders", lambda: ["h264_nvenc", "libx264"])
    monkeypatch.setattr(recorder, "ffmpeg_path", lambda: "ffmpeg")
    monkeypatch.setattr(recorder, "make_indicator", Indicator)
    monkeypatch.setattr(recorder, "play_sound", lambda kind: env.events.append(f"sound:{kind}"))
    monkeypatch.setattr(recorder, "SystemAudio", NoAudio)
    monkeypatch.setattr(recorder, "START_MIN_S", 0.02)
    monkeypatch.setattr(recorder, "START_GRACE_S", 0.3)
    monkeypatch.setattr(recorder, "RECORDER", recorder.Recorder())
    recorder.settings_path().unlink(missing_ok=True)
    yield env
    recorder.RECORDER.shutdown()
    recorder.settings_path().unlink(missing_ok=True)


def status(client):
    return client.get("/api/record/status").get_json()


# ---------------- settings and options ----------------
def test_options_and_settings_round_trip(client, env):
    options = client.get("/api/record/options").get_json()
    assert options["supported"] is True
    assert [m["index"] for m in options["monitors"]] == [0, 1]
    assert set(options["monitors"][0]) == {"index", "name", "width", "height", "primary"}
    assert options["mics"] == ["Mic A"]
    assert [e["id"] for e in options["encoders"]] == ["auto", "h264_nvenc", "libx264"]
    assert options["settings"] == recorder.DEFAULT_SETTINGS
    assert options["hotkey_ok"] is False and options["hotkey_error"] is None

    patch = {"monitor": 1, "resolution": 720, "fps": 60, "mic": "Mic A", "system_audio": False,
             "encoder": "libx264", "hotkey": "ctrl+shift+f9"}
    saved = client.post("/api/record/settings", json=patch)
    assert saved.status_code == 200
    expected = {**patch, "hotkey": "Ctrl+Shift+F9"}
    assert saved.get_json()["settings"] == expected
    assert client.get("/api/record/options").get_json()["settings"] == expected
    assert recorder.load_settings() == expected
    partial = client.post("/api/record/settings", json={"mic": None}).get_json()["settings"]
    assert partial == {**expected, "mic": None}


@pytest.mark.parametrize("patch", [{"fps": 25}, {"fps": True}, {"resolution": 500}, {"monitor": 7}, {"monitor": -1},
                                   {"mic": 3}, {"system_audio": "yes"}, {"encoder": "mpeg4"}, {"hotkey": "R"},
                                   {"other": 1}])
def test_bad_settings_are_rejected_and_not_saved(client, env, patch):
    response = client.post("/api/record/settings", json={"fps": 120, **patch})
    assert response.status_code == 400
    assert response.get_json()["error"]
    assert recorder.load_settings() == recorder.DEFAULT_SETTINGS


def test_non_object_settings_are_rejected(client, env):
    assert client.post("/api/record/settings", json=[1]).status_code == 400


def test_corrupt_settings_file_falls_back_to_defaults(env):
    recorder.settings_path().write_text('{"fps": 999, "resolution": 720, ', encoding="utf-8")
    assert recorder.load_settings() == recorder.DEFAULT_SETTINGS
    recorder.settings_path().write_text('{"fps": 999, "resolution": 720}', encoding="utf-8")
    assert recorder.load_settings() == {**recorder.DEFAULT_SETTINGS, "resolution": 720}


def test_unsupported_platform(client, monkeypatch):
    monkeypatch.setattr(recorder.sys, "platform", "linux")
    options = client.get("/api/record/options").get_json()
    assert options["supported"] is False and options["platform"] == "linux"
    assert options["monitors"] == options["mics"] == options["encoders"] == []
    assert options["system_audio"] is False and options["settings"]["hotkey"]
    response = client.post("/api/record/start")
    assert response.status_code == 400
    assert response.get_json()["error"] == "La grabación nativa solo está disponible en Windows."


@pytest.mark.parametrize("headers", [{"Host": "evil.example"}, {"Sec-Fetch-Site": "cross-site"},
                                     {"Origin": "http://evil.example"}])
def test_routes_stay_behind_the_local_origin_guard(client, env, headers):
    assert client.post("/api/record/start", headers=headers).status_code == 403
    assert client.post("/api/record/settings", json={"fps": 60}, headers=headers).status_code == 403
    assert env.procs == []


# ---------------- state machine ----------------
def test_start_stop_records_and_imports(client, env):
    assert status(client) == {"state": "idle", "elapsed": 0.0, "size_bytes": 0, "error": None, "last": None}
    started = client.post("/api/record/start", json={"fps": 60})
    assert started.status_code == 200 and started.get_json()["status"]["state"] == "recording"
    assert after(env.procs[0].args, "-r") == "60"
    assert after(env.procs[0].args, "-c:v") == "h264_nvenc"      # "auto" takes the first working GPU encoder
    assert recorder.load_settings()["fps"] == 30                  # overrides are not persisted
    assert status(client)["size_bytes"] == 2048
    assert client.post("/api/record/start").status_code == 409
    assert len(env.procs) == 1

    stopped = client.post("/api/record/stop")
    assert stopped.status_code == 200 and stopped.get_json()["ok"] is True
    assert recorder.RECORDER.wait_idle(5)
    assert env.procs[0].written == b"q"
    remux = env.remuxed[0]
    assert remux[remux.index("-c") + 1] == "copy" and "+faststart" in remux and remux[-1].endswith(".mp4")
    name, src, source_type = env.registered[0]
    assert name.startswith("Grabación ") and len(name) == len("Grabación 2026-12-27 19-30-05")
    assert src.suffix == ".mp4" and source_type == "upload"
    assert not Path(env.procs[0].args[-1]).exists()               # the mkv is gone once imported
    after_stop = status(client)
    assert after_stop["state"] == "idle" and after_stop["error"] is None
    assert after_stop["last"] == {"seq": 1, "asset_id": 41, "name": name}
    assert env.events == ["overlay", "sound:start", "sound:stop", "saved"]

    assert client.post("/api/record/start").status_code == 200
    assert client.post("/api/record/stop").status_code == 200
    assert recorder.RECORDER.wait_idle(5)
    assert status(client)["last"]["seq"] == 2


def test_stop_while_idle_is_a_conflict(client, env):
    response = client.post("/api/record/stop")
    assert response.status_code == 409 and response.get_json()["error"]


def test_toggle_starts_and_stops(env):
    recorder.RECORDER.toggle()
    assert recorder.RECORDER.status()["state"] == "recording"
    recorder.RECORDER.toggle()
    assert recorder.RECORDER.wait_idle(5)
    assert len(env.registered) == 1


def test_ddagrab_early_exit_falls_back_to_gdigrab(client, env):
    env.dies = lambda args: any(a.startswith("ddagrab") for a in args)
    assert client.post("/api/record/start").status_code == 200
    assert ["gdigrab" in p.args for p in env.procs] == [False, True]
    assert status(client)["state"] == "recording"


def test_start_failure_reports_the_last_ffmpeg_line(client, env):
    env.dies = lambda args: True
    response = client.post("/api/record/start")
    assert response.status_code == 500
    assert "Could not open capture" in response.get_json()["error"]
    state = status(client)
    assert state["state"] == "error" and "Could not open capture" in state["error"]
    assert env.registered == []


def test_ffmpeg_dying_while_recording_keeps_what_was_recorded(client, env):
    assert client.post("/api/record/start").status_code == 200
    env.procs[0].finish(1)
    assert recorder.RECORDER.wait_idle(5)
    state = status(client)
    assert state["state"] == "error" and state["error"]
    assert state["last"]["seq"] == 1
    assert client.post("/api/record/start").status_code == 200       # a new start clears the error
    assert status(client)["error"] is None


def test_failed_import_keeps_the_recording_file(client, env, monkeypatch):
    def broken(*_):
        raise RuntimeError("disk full")

    monkeypatch.setattr(recorder.ingest, "register_asset", broken)
    client.post("/api/record/start")
    client.post("/api/record/stop")
    assert recorder.RECORDER.wait_idle(5)
    mkv = Path(env.procs[0].args[-1])
    state = status(client)
    assert state["state"] == "error" and str(mkv) in state["error"] and state["last"] is None
    assert mkv.exists()
    assert env.events[-1] == "failed"


@pytest.fixture
def fresh_hotkey(monkeypatch):
    """No saved recorder settings and no hotkey picked yet."""
    recorder.settings_path().unlink(missing_ok=True)
    monkeypatch.setattr(recorder, "_effective_hotkey", None)


class _FakeListener:
    """Stands in for the Win32 hotkey thread: some combos are already taken by other apps."""

    def __init__(self, taken):
        self.taken, self.tried, self.ok, self.error = set(taken), [], False, None

    def set(self, text):
        self.tried.append(text)
        self.ok = text not in self.taken
        self.error = None if self.ok else "Ese atajo ya lo usa otra aplicación."
        return self.ok, self.error


def test_default_hotkey_falls_back_to_the_first_free_combo(monkeypatch, fresh_hotkey):
    fake = _FakeListener(taken={"Ctrl+Alt+R"})
    monkeypatch.setattr(recorder, "_listener", fake)
    recorder.apply_hotkey()
    assert fake.tried[:2] == ["Ctrl+Alt+R", recorder.DEFAULT_HOTKEYS[1]]
    assert recorder.effective_settings()["hotkey"] == recorder.DEFAULT_HOTKEYS[1]
    assert recorder._hotkey_state() == {"hotkey_ok": True, "hotkey_error": None}


def test_a_hotkey_the_user_chose_is_never_swapped(client, monkeypatch, fresh_hotkey):
    fake = _FakeListener(taken={"Ctrl+Shift+F9"})
    monkeypatch.setattr(recorder, "_listener", fake)
    data = client.post("/api/record/settings", json={"hotkey": "Ctrl+Shift+F9"}).get_json()
    assert data["settings"]["hotkey"] == "Ctrl+Shift+F9"
    assert data["hotkey_ok"] is False and "otra aplicación" in data["hotkey_error"]
    assert fake.tried[-1] == "Ctrl+Shift+F9" and len(set(fake.tried)) == 1


def test_changing_other_settings_keeps_the_hotkey_on_automatic(client, monkeypatch, fresh_hotkey):
    fake = _FakeListener(taken={"Ctrl+Alt+R"})
    monkeypatch.setattr(recorder, "_listener", fake)
    recorder.apply_hotkey()
    data = client.post("/api/record/settings", json={"fps": 60}).get_json()
    assert data["settings"]["fps"] == 60
    assert data["settings"]["hotkey"] == recorder.DEFAULT_HOTKEYS[1] and data["hotkey_ok"] is True
    assert "hotkey" not in json.loads(recorder.settings_path().read_text(encoding="utf-8"))


# ---- regressions found by the concurrency review ----
def test_shutdown_while_starting_saves_the_recording(env, monkeypatch):
    rec = recorder.Recorder()
    entered, release = threading.Event(), threading.Event()
    real = rec._launch

    def slow(s, m):
        entered.set()
        release.wait(5)
        return real(s, m)
    monkeypatch.setattr(rec, "_launch", slow)
    real_wait = rec.wait_idle
    monkeypatch.setattr(rec, "wait_idle", lambda t=None: real_wait(3))
    a = threading.Thread(target=rec.start)
    a.start()
    entered.wait(5)
    b = threading.Thread(target=rec.shutdown)
    b.start()
    time.sleep(0.2)
    release.set()
    a.join(10)
    b.join(10)
    try:
        assert rec.state == "idle"
        assert env.registered
    finally:
        if rec.state == "recording":
            rec.stop()


def test_late_idle_set_does_not_mark_a_new_recording_idle(env, monkeypatch):
    rec = recorder.Recorder()
    rec.start()
    reached, release = threading.Event(), threading.Event()
    real_set = rec._idle.set

    def gated():
        if threading.current_thread().name == "clipforge-recorder-save" and not reached.is_set():
            reached.set()
            release.wait(2)
        real_set()
    monkeypatch.setattr(rec._idle, "set", gated)
    a = threading.Thread(target=rec.stop)
    a.start()
    assert reached.wait(5)
    started = threading.Event()
    b = threading.Thread(target=lambda: (rec.start(), started.set()))
    b.start()
    started.wait(1)
    release.set()
    a.join(10)
    b.join(10)
    try:
        assert rec.state == "recording"
        assert not rec._idle.is_set()
    finally:
        rec.stop()


def test_cleanup_failure_after_register_keeps_the_library_file(env, monkeypatch):
    rec = recorder.Recorder()
    rec.start()
    real = Path.unlink

    def locked(self, missing_ok=False):
        if self.suffix == ".mkv":
            raise PermissionError(32, "used by another process")
        return real(self, missing_ok=missing_ok)
    monkeypatch.setattr(Path, "unlink", locked)
    rec.stop()
    rec.wait_idle(5)
    assert env.registered
    assert env.registered[0][1].exists()


def test_system_audio_slow_device_is_not_reported_as_started(monkeypatch):
    gate = threading.Event()

    class Stream:
        def __enter__(self):
            gate.wait(3)
            return self

        def __exit__(self, *a):
            pass

        def flush(self):
            pass
    fake = types.SimpleNamespace(default_speaker=lambda: types.SimpleNamespace(id=1),
                                 get_microphone=lambda *a, **k: types.SimpleNamespace(recorder=lambda **k: Stream()))
    monkeypatch.setitem(sys.modules, "soundcard", fake)
    audio = recorder.SystemAudio()
    real_wait = audio._ready.wait
    monkeypatch.setattr(audio._ready, "wait", lambda t=None: real_wait(0.2))   # 5 s in production
    threading.Timer(0.6, gate.set).start()
    assert audio.start(recorder._free_port()) is False
