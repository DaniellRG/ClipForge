"""Desktop shell uses an embedded window and closes its private server on exit."""


import pytest


@pytest.fixture(autouse=True)
def _no_blueprint_registration(monkeypatch):
    """main.app has already served requests in this session; registering routes now is not allowed."""
    from app import updates
    monkeypatch.setattr(updates, "register", lambda app: None)
    from app import main
    monkeypatch.setattr(main, "startup_housekeeping", lambda: None)
    had_existing = "EXISTING_DESKTOP_INSTALL" in main.app.config
    prev_existing = main.app.config.get("EXISTING_DESKTOP_INSTALL")
    yield
    if had_existing:
        main.app.config["EXISTING_DESKTOP_INSTALL"] = prev_existing
    else:
        main.app.config.pop("EXISTING_DESKTOP_INSTALL", None)


class _Server:
    effective_port = 43127

    def __init__(self):
        self.run_called = False
        self.closed = False

    def run(self):
        self.run_called = True

    def close(self):
        self.closed = True


def test_desktop_window_uses_loopback_and_closes_server(monkeypatch):
    import threading
    import waitress
    from app import db

    import app.desktop as desktop

    server = _Server()
    monkeypatch.setattr(desktop, "_acquire_single_instance", lambda: object())
    monkeypatch.setattr(desktop, "_release_single_instance", lambda lock: None)
    monkeypatch.setattr(waitress, "create_server", lambda app, **kwargs: server)
    monkeypatch.setattr(desktop, "_wait_until_ready", lambda url, **kwargs: True)
    recovered = []
    from app import main
    monkeypatch.setattr(main, "startup_housekeeping", lambda: recovered.append(True))

    windows = []
    started = []

    class Window:
        pass

    class Webview:
        @staticmethod
        def create_window(title, url, **kwargs):
            windows.append((title, url, kwargs))
            return Window()

        @staticmethod
        def start(**kwargs):
            started.append((threading.get_ident(), kwargs))

    monkeypatch.setitem(__import__("sys").modules, "webview", Webview)

    assert desktop.run() == 0

    assert len(windows) == 1
    title, url, _options = windows[0]
    assert title == "ClipForge Studio"
    assert url == f"http://127.0.0.1:{server.effective_port}"
    assert started[0][0] == threading.main_thread().ident
    assert started[0][1]["gui"] == "edgechromium"
    assert started[0][1]["icon"].lower().endswith(".ico")
    assert "single_instance" not in started[0][1]
    assert recovered == [True]
    assert server.run_called is True
    assert server.closed is True


def test_desktop_exits_without_starting_a_second_instance(monkeypatch):
    import app.desktop as desktop

    monkeypatch.setattr(desktop, "_acquire_single_instance", lambda: None)

    assert desktop.run() == 0


def test_windows_named_mutex_rejects_a_second_desktop_instance():
    import os
    import pytest
    import app.desktop as desktop

    if os.name != "nt":
        pytest.skip("The desktop instance mutex is Windows-specific")

    first = desktop._acquire_single_instance()
    try:
        assert first is not None
        assert desktop._acquire_single_instance() is None
    finally:
        desktop._release_single_instance(first)


def test_desktop_closes_server_when_startup_readiness_times_out(monkeypatch):
    import pytest
    import waitress
    import app.desktop as desktop

    server = _Server()
    monkeypatch.setattr(desktop, "_acquire_single_instance", lambda: object())
    monkeypatch.setattr(desktop, "_release_single_instance", lambda lock: None)
    monkeypatch.setattr(waitress, "create_server", lambda app, **kwargs: server)
    monkeypatch.setattr(desktop, "_wait_until_ready", lambda url, **kwargs: False)

    class Webview:
        pass

    monkeypatch.setitem(__import__("sys").modules, "webview", Webview)

    with pytest.raises(RuntimeError, match="no respondió al iniciar"):
        desktop.run()

    assert server.closed is True



def test_desktop_runs_the_chosen_update_installer_after_the_server_stopped(monkeypatch):
    import sys
    import waitress
    import app.desktop as desktop
    from app import db, updates

    order = []
    server = _Server()
    server.close = lambda: order.append("server closed")
    monkeypatch.setattr(desktop, "_acquire_single_instance", lambda: object())
    monkeypatch.setattr(desktop, "_release_single_instance", lambda lock: order.append("lock released"))
    monkeypatch.setattr(waitress, "create_server", lambda app, **kwargs: server)
    monkeypatch.setattr(desktop, "_wait_until_ready", lambda url, **kwargs: True)
    monkeypatch.setattr(db, "recover_interrupted_jobs", lambda: None)
    monkeypatch.setattr(updates, "run_pending_installer", lambda: order.append("installer"))

    class Webview:
        create_window = staticmethod(lambda *a, **k: None)
        start = staticmethod(lambda **k: order.append("window closed"))

    monkeypatch.setitem(sys.modules, "webview", Webview)

    assert desktop.run() == 0
    assert order == ["window closed", "server closed", "lock released", "installer"]


def test_desktop_exits_at_once_after_launching_the_update_installer(monkeypatch):
    """Nothing may keep ClipForgeStudio.exe locked while the installer replaces it (DeleteFile error 5)."""
    import sys
    import waitress
    import app.desktop as desktop
    from app import db, updates

    exits = []
    monkeypatch.setattr(desktop, "_acquire_single_instance", lambda: object())
    monkeypatch.setattr(desktop, "_release_single_instance", lambda lock: None)
    monkeypatch.setattr(waitress, "create_server", lambda app, **kwargs: _Server())
    monkeypatch.setattr(desktop, "_wait_until_ready", lambda url, **kwargs: True)
    monkeypatch.setattr(db, "recover_interrupted_jobs", lambda: None)
    monkeypatch.setattr(desktop.sys, "platform", "win32")
    monkeypatch.setattr(desktop.os, "_exit", lambda code: exits.append(code))

    class Webview:
        create_window = staticmethod(lambda *a, **k: None)
        start = staticmethod(lambda **k: None)

    monkeypatch.setitem(sys.modules, "webview", Webview)
    monkeypatch.setattr(updates, "run_pending_installer", lambda: False)
    desktop.run()
    assert exits == []                                   # no update chosen: a normal exit
    monkeypatch.setattr(updates, "run_pending_installer", lambda: True)
    desktop.run()
    assert exits == [0]


def test_request_shutdown_closes_the_window(monkeypatch):
    import sys
    import app.desktop as desktop

    destroyed = []

    class Window:
        def destroy(self):
            destroyed.append(True)

    class Webview:
        windows = [Window()]

    monkeypatch.setitem(sys.modules, "webview", Webview)
    assert desktop.request_shutdown(delay=0) is True
    import time
    deadline = time.time() + 2
    while not destroyed and time.time() < deadline:
        time.sleep(0.01)
    assert destroyed == [True]


def test_request_shutdown_without_a_window_is_a_no_op(monkeypatch):
    import sys
    import app.desktop as desktop

    class Webview:
        windows = []

    monkeypatch.setitem(sys.modules, "webview", Webview)
    assert desktop.request_shutdown(delay=0) is False
    monkeypatch.delitem(sys.modules, "webview")
    assert desktop.request_shutdown(delay=0) is False


def test_desktop_installs_the_av_stand_in_before_the_app_loads(monkeypatch):
    import sys
    import waitress
    import app.desktop as desktop
    from app import av_stub, db

    calls = []
    monkeypatch.setattr(av_stub, "ensure", lambda: calls.append("ensure"))
    monkeypatch.setattr(desktop, "_acquire_single_instance", lambda: object())
    monkeypatch.setattr(desktop, "_release_single_instance", lambda lock: None)
    monkeypatch.setattr(waitress, "create_server", lambda app, **kwargs: _Server())
    monkeypatch.setattr(desktop, "_wait_until_ready", lambda url, **kwargs: True)
    monkeypatch.setattr(db, "recover_interrupted_jobs", lambda: None)

    class Webview:
        create_window = staticmethod(lambda *a, **k: None)
        start = staticmethod(lambda **k: None)

    monkeypatch.setitem(sys.modules, "webview", Webview)
    desktop.run()
    assert calls == ["ensure"]    # /api/health imports faster_whisper, which needs `av` to be importable


def test_linux_desktop_runs_the_chosen_update_installer_when_the_window_closes(monkeypatch):
    """Linux: 'Reiniciar' closed the window but never started the installer, so the app stayed closed and old."""
    import sys
    import waitress
    import app.desktop as desktop
    from app import db, updates

    ran, exits = [], []
    monkeypatch.setattr(desktop, "_acquire_single_instance", lambda: object())
    monkeypatch.setattr(desktop, "_release_single_instance", lambda lock: None)
    monkeypatch.setattr(waitress, "create_server", lambda app, **kwargs: _Server())
    monkeypatch.setattr(desktop, "_wait_until_ready", lambda url, **kwargs: True)
    monkeypatch.setattr(db, "recover_interrupted_jobs", lambda: None)
    monkeypatch.setattr(desktop.sys, "platform", "linux")
    monkeypatch.setattr(desktop.os, "_exit", lambda code: exits.append(code))
    monkeypatch.setattr(updates, "run_pending_installer", lambda: ran.append(True) or True)

    class Webview:
        create_window = staticmethod(lambda *a, **k: None)
        start = staticmethod(lambda **k: None)

    monkeypatch.setitem(sys.modules, "webview", Webview)
    assert desktop.run() == 0 or exits == [0]
    assert ran == [True]
    assert exits == [0]
