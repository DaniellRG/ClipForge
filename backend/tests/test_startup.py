"""Startup readiness and port conflicts (H-18)."""
import socket

from app import main


def _listening_socket():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen()
    return s


def test_occupied_port_by_other_program_fails_with_clear_message(capsys, monkeypatch):
    s = _listening_socket()
    monkeypatch.setattr(main, "_clipforge_running", lambda url: False)
    try:
        assert main.run(port=s.getsockname()[1]) == 1
    finally:
        s.close()
    out = capsys.readouterr().out
    assert "ocupado" in out and "CLIPFORGE_PORT" in out


def test_already_running_instance_is_reused(monkeypatch):
    s = _listening_socket()
    port = s.getsockname()[1]
    opened = []
    monkeypatch.setattr(main, "_clipforge_running", lambda url: True)
    monkeypatch.setattr(main.webbrowser, "open", opened.append)
    try:
        assert main.run(port=port, open_browser=True) == 0
    finally:
        s.close()
    assert opened == [f"http://127.0.0.1:{port}"]


def test_browser_opens_only_after_health_responds(monkeypatch):
    answers = iter([False, False, True])
    opened = []
    monkeypatch.setattr(main, "_clipforge_running", lambda url: next(answers))
    monkeypatch.setattr(main.webbrowser, "open", opened.append)
    monkeypatch.setattr(main.time, "sleep", lambda s: None)
    assert main._open_when_ready("http://127.0.0.1:1", timeout=5) is True
    assert opened == ["http://127.0.0.1:1"]


def test_browser_not_opened_if_server_never_ready(monkeypatch, capsys):
    clock = iter(range(0, 1000, 10))
    opened = []
    monkeypatch.setattr(main, "_clipforge_running", lambda url: False)
    monkeypatch.setattr(main.webbrowser, "open", opened.append)
    monkeypatch.setattr(main.time, "sleep", lambda s: None)
    monkeypatch.setattr(main.time, "monotonic", lambda: next(clock))
    assert main._open_when_ready("http://127.0.0.1:1", timeout=30) is False
    assert opened == []
    assert "no respondió" in capsys.readouterr().out


def test_second_launch_does_not_interrupt_running_jobs(monkeypatch):
    """A second run.bat on an occupied port must not touch the first instance's jobs."""
    from app import db
    jid = db.ex("INSERT INTO jobs(type,status) VALUES('export','running')")
    s = _listening_socket()
    monkeypatch.setattr(main, "_clipforge_running", lambda url: True)
    try:
        assert main.run(port=s.getsockname()[1]) == 0
    finally:
        s.close()
    db.init_db()  # schema migration alone must not recover jobs either
    assert db.one("SELECT status FROM jobs WHERE id=?", (jid,))["status"] == "running"


def test_startup_recovery_marks_orphaned_jobs_interrupted():
    from app import db
    jid = db.ex("INSERT INTO jobs(type,status) VALUES('export','running')")
    db.recover_interrupted_jobs()
    assert db.one("SELECT status FROM jobs WHERE id=?", (jid,))["status"] == "interrupted"
