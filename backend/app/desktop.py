"""Desktop entry point for the existing local ClipForge web application."""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path


def _resource_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parents[2]


def _wait_until_ready(url: str, timeout: float = 60) -> bool:
    from .main import _clipforge_running

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _clipforge_running(url):
            return True
        time.sleep(0.25)
    return False


def _webview_storage() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        path = base / "ClipForgeStudio" / "WebView2"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
        path = base / "clipforge-studio" / "webview"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _acquire_single_instance():
    if os.name != "nt":
        return True
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.argtypes = (ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.ReleaseMutex.argtypes = (ctypes.c_void_p,)
    kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
    handle = kernel32.CreateMutexW(None, True, "Local\\ClipForgeStudioDesktop")
    if not handle:
        raise OSError(ctypes.get_last_error(), "Could not create the ClipForge instance lock")
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        kernel32.CloseHandle(handle)
        return None
    return (kernel32, handle)


def _release_single_instance(lock) -> None:
    if os.name == "nt" and isinstance(lock, tuple):
        kernel32, handle = lock
        kernel32.ReleaseMutex(handle)
        kernel32.CloseHandle(handle)


def request_shutdown(delay: float = 0.6) -> bool:
    """Close the app window (which ends run()). False when there is no window, e.g. in a browser run."""
    webview = sys.modules.get("webview")
    windows = list(getattr(webview, "windows", None) or [])
    if not windows:
        return False

    def close():
        for window in windows:
            try:
                window.destroy()
            except Exception:
                pass

    threading.Timer(delay, close).start()  # lets the HTTP response that asked for it go out first
    return True


def _desktop_main():
    # main initializes the database on import, even on a brand new installation.
    from .config import DB_PATH
    existing_install = DB_PATH.exists()
    from . import main

    main.app.config["EXISTING_DESKTOP_INSTALL"] = existing_install
    return main


def run() -> int:
    """Start a private loopback server and show it in a native desktop window."""
    lock = _acquire_single_instance()
    if lock is None:
        return 0

    from waitress import create_server
    import webview

    # PyAV is not shipped (GPL FFmpeg libraries); faster-whisper only needs `import av` to succeed.
    from . import av_stub
    av_stub.ensure()

    main = _desktop_main()
    from . import recorder, updates

    updates.register(main.app)
    server = create_server(
        main.app,
        host="127.0.0.1",
        port=0,
        threads=16,
        max_request_body_size=20 * 1024**3,
    )
    url = f"http://127.0.0.1:{server.effective_port}"
    server_thread = threading.Thread(target=server.run, name="clipforge-server", daemon=True)
    server_thread.start()

    try:
        if not _wait_until_ready(url):
            raise RuntimeError("ClipForge no respondió al iniciar. Reiniciá la aplicación.")

        main.startup_housekeeping()   # same sweeps as the browser run: jobs, caches, render dirs
        recorder.start_hotkey()       # global record shortcut (Windows only)

        root = _resource_root()
        icon = root / "packaging" / "assets" / ("clipforge.ico" if sys.platform == "win32" else "clipforge.png")
        webview.create_window(
            "ClipForge Studio",
            url,
            min_size=(1000, 650),
            background_color="#101319",
        )
        options = {"icon": str(icon), "storage_path": str(_webview_storage()), "private_mode": False}
        if sys.platform == "win32":
            options["gui"] = "edgechromium"
        elif sys.platform.startswith("linux"):
            options["gui"] = os.environ.get("CLIPFORGE_WEBVIEW", "gtk")
        webview.start(**options)
        return 0
    finally:
        try:
            recorder.shutdown()   # a recording in progress is saved before the app exits
        except Exception:
            pass
        server.close()
        server_thread.join(timeout=5)
        _release_single_instance(lock)
        # The installer chosen in the update dialog needs the app's files released first. This runs on every
        # platform: on Linux the update script replaces the app folder and starts the new version itself.
        try:
            launched = updates.run_pending_installer()
        except Exception:
            launched = False
        if launched:
            # Leftover threads must not keep ClipForgeStudio.exe locked while the installer replaces it
            # (Inno Setup's "DeleteFile falló; código 5"). Projects and recordings are already saved.
            os._exit(0)
