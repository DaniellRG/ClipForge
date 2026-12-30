"""YouTube refuses (403) some media URLs it has just signed: the sections are asked for again with a new extraction."""
import re
from pathlib import Path

import pytest

from app import ingest

URL = "https://www.youtube.com/watch?v=aaaaaaaaaaa"
RANGES = [{"start_ms": i * 10000, "end_ms": i * 10000 + 5000} for i in range(3)]
REFUSED = "ERROR: ffmpeg exited with code 3436169992"


@pytest.fixture
def youtube(monkeypatch):
    """Each extraction follows the next plan: how many sections it writes before raising (None: all of them)."""
    import yt_dlp
    state = {"plan": [], "asked": [], "error": REFUSED}

    class FakeYDL:
        def __init__(self, opts):
            self.opts = opts

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def prepare_filename(self, info):
            return self.opts["outtmpl"].replace("%(ext)s", "mp4")

        def extract_info(self, url, download=True):
            sections = list(self.opts["download_ranges"]({}, self))
            state["asked"].append([int(s["start_time"]) for s in sections])
            limit = state["plan"].pop(0) if state["plan"] else None
            for number, _ in enumerate(sections if limit is None else sections[:limit], 1):
                name = re.sub(r"%\(section_number\)03d", f"{number:03d}", self.opts["outtmpl"]).replace("%(ext)s", "mp4")
                Path(name).write_bytes(b"video")
            if limit is not None:
                raise RuntimeError(state["error"])
            return {}

    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    monkeypatch.setattr(ingest, "ffbin", lambda name: name)
    monkeypatch.setattr(ingest, "probe", lambda path: {"kind": "video", "duration_ms": 5000})
    monkeypatch.setattr(ingest, "LINK_RETRY_WAIT_S", 0)
    return state


def _batch(tmp_path):
    return ingest.yt_download_ranges(URL, RANGES, tmp_path, lambda *a: None, batch_extract=True)


def test_ai_batch_asks_again_only_for_the_refused_sections(youtube, tmp_path):
    youtube["plan"] = [1, 0]
    clips, warning = _batch(tmp_path)
    assert [c["start_ms"] for c in clips] == [0, 10000, 20000] and warning is None
    assert youtube["asked"] == [[0, 10, 20], [10, 20], [10, 20]]
    assert len({c["path"] for c in clips}) == 3


def test_ai_batch_keeps_what_it_got_when_the_rest_is_always_refused(youtube, tmp_path):
    youtube["plan"] = [1] + [0] * 9
    clips, warning = _batch(tmp_path)
    assert [c["start_ms"] for c in clips] == [0] and "rechazó" in warning and "ffmpeg" not in warning
    assert len(youtube["asked"]) == ingest.LINK_ATTEMPTS


def test_other_errors_are_not_retried(youtube, tmp_path):
    youtube.update(plan=[0] * 9, error="ERROR: This video is unavailable")
    with pytest.raises(RuntimeError, match="El video no existe"):
        _batch(tmp_path)
    assert len(youtube["asked"]) == 1


def test_marked_clips_retry_and_then_explain(youtube, tmp_path):
    youtube["plan"] = [0]
    assert len(ingest.yt_download_ranges(URL, RANGES[:1], tmp_path, lambda *a: None)) == 1
    youtube["plan"] = [0] * 9
    with pytest.raises(RuntimeError, match="rechazó la descarga"):
        ingest.yt_download_ranges(URL, RANGES[:1], tmp_path / "b", lambda *a: None)
