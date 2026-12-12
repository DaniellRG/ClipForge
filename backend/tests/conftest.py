"""Shared fixtures. Storage is redirected to a throwaway directory BEFORE the app is imported,
so tests never touch the real ClipForgeStudioData folder."""
import os
import shutil
import tempfile
import time
from pathlib import Path

import pytest

_STORAGE = Path(tempfile.mkdtemp(prefix="clipforge-tests-"))
os.environ["CLIPFORGE_STORAGE"] = str(_STORAGE)

from app import main  # noqa: E402  (must come after the env override)
from app import db  # noqa: E402

LOCAL = {"Host": "127.0.0.1:8000"}


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(_STORAGE, ignore_errors=True)


@pytest.fixture(autouse=True)
def clean_db():
    for table in ("assets", "words", "segments", "projects", "ai_clips", "exports", "jobs", "caption_styles"):
        db.ex(f"DELETE FROM {table}")
    yield


@pytest.fixture
def client():
    main.app.config["TESTING"] = True
    with main.app.test_client() as c:
        c.environ_base["HTTP_HOST"] = LOCAL["Host"]
        yield c


@pytest.fixture
def storage():
    return _STORAGE


def wait_job(jid, timeout=10):
    """Poll a job row until it reaches a terminal state."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        row = db.one("SELECT * FROM jobs WHERE id=?", (jid,))
        if row and row["status"] not in ("queued", "running"):
            return row
        time.sleep(0.02)
    raise AssertionError(f"job {jid} did not finish in {timeout}s")
