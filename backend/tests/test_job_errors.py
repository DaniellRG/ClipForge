"""A failed job tells the user what happened; a programming error never shows Python text."""
import pytest

from app.jobs import start_job


def _failed(wait_job, error):
    def fn(upd):
        raise error
    row = wait_job(start_job("test", fn))
    assert row["status"] == "failed"
    return row["error"]


@pytest.mark.parametrize("error", [
    NameError("name 'aid' is not defined"), KeyError("duration"), TypeError("'NoneType' object is not subscriptable"),
    AttributeError("'NoneType' object has no attribute 'get'"), IndexError("list index out of range"), ZeroDivisionError("division by zero"),
])
def test_programming_errors_are_not_shown_raw(error):
    from conftest import wait_job
    shown = _failed(wait_job, error)
    assert shown.startswith("Ocurrió un error interno") and str(error) not in shown


def test_messages_written_for_the_user_are_kept():
    from conftest import wait_job
    assert _failed(wait_job, RuntimeError("No encuentro FFmpeg.")) == "No encuentro FFmpeg."
    assert _failed(wait_job, ValueError("El tramo es muy corto.")) == "El tramo es muy corto."


def test_a_missing_module_is_named_in_spanish():
    from conftest import wait_job
    shown = _failed(wait_job, ModuleNotFoundError("No module named 'yt_dlp'", name="yt_dlp"))
    assert "yt_dlp" in shown and "No module" not in shown


def test_exports_folder_that_cannot_open_says_where_the_videos_are(client, monkeypatch):
    from app import main

    def broken(*a, **k):
        raise FileNotFoundError(2, "No such file or directory", "xdg-open")
    monkeypatch.setattr(main.subprocess, "Popen", broken)
    monkeypatch.setattr(main.os, "startfile", broken, raising=False)
    error = client.post("/api/open-exports-folder", json={}).get_json()["error"]
    assert str(main.EXPORTS) in error and "Errno" not in error
