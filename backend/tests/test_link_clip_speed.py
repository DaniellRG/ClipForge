"""Faster clips from links: keyframe cuts for AI sections, small audio for analysis, heatmap prior,
downloads through their own extraction (as in 1.0.7) and parallel manual sections. Nothing here touches the network (yt-dlp is faked)."""
import json
import shutil
import threading
from pathlib import Path

import pytest

from app import ai, ingest, main
from conftest import wait_job
from test_stream_clips import YOUTUBE, KICK, small_video  # noqa: F401  (fixture)


class FakeYDL:
    calls = []
    source = None
    concurrent = 0
    peak = 0
    lock = threading.Lock()
    delay = None

    def __init__(self, opts):
        self.opts = opts

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def _write(self, info):
        template = self.opts["outtmpl"].replace("%(ext)s", "mp4").replace("%(section_number)03d", "001")
        Path(template).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(FakeYDL.source, template)
        info["filepath"] = template
        if "section_number" in self.opts["outtmpl"]:  # batch: one file per requested section
            sections = self.opts["download_ranges"](info, self)
            for section in sections:
                shutil.copy(FakeYDL.source, self.opts["outtmpl"].replace("%(ext)s", "mp4")
                            .replace("%(section_number)03d", f"{section['index']:03d}"))

    def extract_info(self, url, download=True, reused=False):
        FakeYDL.calls.append({"kind": "extract", "url": url, "opts": self.opts, "download": download})
        info = {"title": "Video", "duration": 60, "webpage_url": url, "formats": [],
                "heatmap": [{"start_time": 0.0, "end_time": 30.0, "value": 1.0}]}
        if not download:
            return info
        with FakeYDL.lock:
            FakeYDL.concurrent += 1
            FakeYDL.peak = max(FakeYDL.peak, FakeYDL.concurrent)
        try:
            if FakeYDL.delay:
                FakeYDL.delay.wait(.3)
            self._write(info)
            return info
        finally:
            with FakeYDL.lock:
                FakeYDL.concurrent -= 1

    def process_ie_result(self, info, download=True):
        FakeYDL.calls.append({"kind": "process", "url": info["webpage_url"], "opts": self.opts, "download": download,
                              "has_formats": "formats" in info})
        with FakeYDL.lock:
            FakeYDL.concurrent += 1
            FakeYDL.peak = max(FakeYDL.peak, FakeYDL.concurrent)
        try:
            if FakeYDL.delay:
                FakeYDL.delay.wait(.3)
            info = dict(info)
            if download:
                self._write(info)
            return info
        finally:
            with FakeYDL.lock:
                FakeYDL.concurrent -= 1

    def prepare_filename(self, info):
        return info.get("filepath", "")


@pytest.fixture
def fake(monkeypatch, small_video):
    import yt_dlp
    FakeYDL.calls, FakeYDL.source, FakeYDL.concurrent, FakeYDL.peak, FakeYDL.delay = [], small_video, 0, 0, None
    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    return FakeYDL


def _seg(a, b, text, conf=.9):
    return {"start_ms": a, "end_ms": b, "text": text, "confidence": conf}


# ---------------- A1: cut mode ----------------
def test_ai_batch_keeps_frame_exact_cuts(fake, tmp_path):
    out, warning = ingest.yt_download_ranges(YOUTUBE, [{"start_ms": 0, "end_ms": 1500}], tmp_path, lambda *a: None,
                                             batch_extract=True)
    assert len(out) == 1 and warning is None
    assert fake.calls[-1]["opts"]["force_keyframes_at_cuts"] is True     # a keyframe cut would start seconds early


def test_manual_sections_keep_frame_exact_cuts(fake, tmp_path):
    out = ingest.yt_download_ranges(YOUTUBE, [{"start_ms": 0, "end_ms": 1500}], tmp_path, lambda *a: None)
    assert len(out) == 1
    assert fake.calls[-1]["opts"]["force_keyframes_at_cuts"] is True


def test_guard_rejects_manual_sections_over_the_slack(fake, tmp_path, monkeypatch):
    monkeypatch.setattr(ingest, "EXACT_CUT_SLACK_MS", 500)  # the 2 s fake file against a 1 s request
    with pytest.raises(RuntimeError, match="más video del tramo"):
        ingest.yt_download_ranges(YOUTUBE, [{"start_ms": 0, "end_ms": 1000}], tmp_path, lambda *a: None)


def test_guard_rejects_ai_sections_over_the_slack(fake, tmp_path, monkeypatch):
    monkeypatch.setattr(ingest, "EXACT_CUT_SLACK_MS", 500)
    with pytest.raises(RuntimeError, match="más video del tramo"):
        ingest.yt_download_ranges(YOUTUBE, [{"start_ms": 0, "end_ms": 1000}], tmp_path, lambda *a: None, batch_extract=True)


# ---------------- A6: analysis audio ----------------
def test_youtube_analysis_audio_keeps_the_proven_selector(fake, tmp_path):
    # 1.0.8 tried "ba[abr<=64]/wa/ba" plus a reused info dict and real AI jobs failed at once with HTTP 400.
    ingest.yt_download_audio_temp(YOUTUBE, tmp_path, lambda *a: None)
    assert fake.calls[-1]["opts"]["format"] == "ba"
    assert fake.calls[-1]["kind"] == "extract" and fake.calls[-1]["download"] is True


def test_kick_analysis_audio_is_unchanged(fake, tmp_path):
    ingest.yt_download_audio_temp(KICK, tmp_path, lambda *a: None, platform="kick")
    assert fake.calls[-1]["opts"]["format"] == "ba/worst"


# ---------------- A2: heatmap prior ----------------
SEGS = [_seg(0, 12000, "Primera parte del video."), _seg(12000, 24000, "Segunda parte del video."),
        _seg(24000, 36000, "Tercera parte del video."), _seg(36000, 48000, "Cuarta parte del video.")]


def _rank(heatmap=None):
    return [(c["start_ms"], c["end_ms"], c["total"]) for c in ai.pick_clips(SEGS, 2, 10, 14, heatmap=heatmap)]


def test_without_heatmap_ranking_is_unchanged():
    assert ai.pick_clips(SEGS, 2, 10, 14) == ai.pick_clips(SEGS, 2, 10, 14, heatmap=None) == ai.pick_clips(SEGS, 2, 10, 14, heatmap=[])
    assert _rank() == [(23850, 36200, 64), (0, 12200, 62)]  # the ranking before the heatmap prior existed
    assert all("repeticiones" not in c["parts"] for c in ai.pick_clips(SEGS, 2, 10, 14))


def test_heatmap_lifts_the_replayed_window_deterministically():
    assert _rank()[0][:2] == (23850, 36200)
    hot = [{"start_time": 36.0, "end_time": 48.0, "value": 1.0}, {"start_time": 0.0, "end_time": 36.0, "value": 0.1}]
    boosted = ai.pick_clips(SEGS, 1, 10, 14, heatmap=hot)
    assert [(c["start_ms"], c["end_ms"], c["total"]) for c in boosted] == [(35850, 48200, 70)]
    assert boosted[0]["parts"]["repeticiones"] == ai.HEATMAP_MAX_BONUS
    assert any("repetido" in r for r in boosted[0]["reasons"])
    assert ai.pick_clips(SEGS, 1, 10, 14, heatmap=hot) == boosted


def test_heatmap_bonus_is_bounded_and_ignores_cold_or_bad_data():
    pts = ai.clean_heatmap([{"start_time": 0, "end_time": 10, "value": 1.0}, {"start_time": "x"}, None,
                            {"start_time": 5, "end_time": 4, "value": .5}, {"start_time": 0, "end_time": 5, "value": 7}])
    assert pts == [(0.0, 10.0, 1.0)]
    assert ai.heatmap_bonus(pts, 0, 10000) == ai.HEATMAP_MAX_BONUS
    assert ai.heatmap_bonus(pts, 20000, 30000) == 0
    assert ai.heatmap_bonus(ai.clean_heatmap([{"start_time": 0, "end_time": 10, "value": .4}]), 0, 10000) == 0
    assert ai.clean_heatmap("nope") == []


# ---------------- downloads extract for themselves ----------------
def test_ai_job_downloads_through_fresh_extractions_and_keeps_the_heatmap(fake, monkeypatch, tmp_path):
    """Audio and sections are each downloaded by their own extract_info(download=True), as in 1.0.7: the sections,
    fetched after a transcription that can take hours, never use stale signed URLs. The heatmap comes from the audio."""
    monkeypatch.setattr(main, "TEMP", tmp_path)
    monkeypatch.setattr(ingest, "register_temporary_asset", lambda name, src, url: (1, {}))
    monkeypatch.setattr(ingest, "delete_temporary_asset", lambda aid: None)
    calls_before_transcribe = []
    monkeypatch.setattr(ai, "transcribe", lambda *a, **k: calls_before_transcribe.append(len(fake.calls)))
    seen = {}

    def score(aid, count, tmin, tmax, upd, replace=True, heatmap=None):
        seen["heatmap"] = heatmap
    monkeypatch.setattr(main, "_score_asset", score)
    monkeypatch.setattr(main, "q", lambda *a, **k: [{"start_ms": 0, "end_ms": 1500, "title": "t", "total": 80, "text": "x",
                                                     "parts_json": "{}", "reasons_json": "[]"}])
    main._youtube_ai_job(YOUTUBE, 1, 30, None, None, lambda *a, **k: None, browser="firefox", platform="youtube")
    assert [(c["kind"], c["download"]) for c in fake.calls] == [("extract", True), ("extract", True)]
    assert calls_before_transcribe == [1]                       # sections are extracted after the transcription
    assert all(c["opts"]["cookiesfrombrowser"] == ("firefox",) for c in fake.calls)
    assert seen["heatmap"] == [{"start_time": 0.0, "end_time": 30.0, "value": 1.0}]


def test_manual_job_sections_extract_for_themselves(client, fake):
    ranges = [{"start_ms": 0, "end_ms": 1500}, {"start_ms": 2000, "end_ms": 3500}, {"start_ms": 4000, "end_ms": 5500}]
    r = client.post("/api/youtube/clips/manual", json={"url": YOUTUBE, "ranges": ranges})
    row = wait_job(r.get_json()["job_id"], timeout=90)
    assert row["status"] == "done", row
    assert len(json.loads(row["result"])["clips"]) == 3
    assert "process" not in [c["kind"] for c in fake.calls]
    downloads = [c for c in fake.calls if c["download"]]
    assert len(downloads) == 3 and all(c["opts"]["force_keyframes_at_cuts"] for c in downloads)


# ---------------- parallel manual sections ----------------
def test_manual_sections_run_in_a_small_pool_and_keep_order(fake, tmp_path):
    fake.delay = threading.Event()
    ranges = [{"start_ms": i * 2000, "end_ms": i * 2000 + 1500, "title": f"c{i}"} for i in range(5)]
    progress = []
    out = ingest.yt_download_ranges(YOUTUBE, ranges, tmp_path, lambda p, m=None: progress.append(p))
    assert [o["title"] for o in out] == [f"c{i}" for i in range(5)]
    assert 2 <= fake.peak <= ingest.RANGE_DOWNLOAD_WORKERS
    assert len({o["path"] for o in out}) == 5


def test_manual_failure_raises_the_first_error_in_order(fake, tmp_path, monkeypatch):
    real = FakeYDL.extract_info

    def flaky(self, url, download=True, **kw):
        if download and "range_002" in self.opts["outtmpl"]:
            raise RuntimeError("boom 2")
        return real(self, url, download, **kw)
    monkeypatch.setattr(FakeYDL, "extract_info", flaky)
    ranges = [{"start_ms": i * 2000, "end_ms": i * 2000 + 1500} for i in range(3)]
    with pytest.raises(RuntimeError, match="boom 2"):
        ingest.yt_download_ranges(YOUTUBE, ranges, tmp_path, lambda *a: None)


def test_manual_ranges_cancel_reaches_the_worker_threads(fake, monkeypatch, tmp_path):
    """Cancelling the job stops sections running on the pool threads (cancellation is per thread)."""
    from app import jobs
    started, real = threading.Event(), FakeYDL.extract_info

    def cancel_inside(self, url, download=True, **kw):
        started.set()
        for _ in range(200):                      # what yt-dlp's FFmpeg run does: it polls the job's cancel event
            jobs.check_cancelled()
            threading.Event().wait(.02)
        return real(self, url, download, **kw)
    monkeypatch.setattr(FakeYDL, "extract_info", cancel_inside)
    out_dir = tmp_path / "ranges"
    ranges = [{"start_ms": i * 1000, "end_ms": i * 1000 + 900} for i in range(3)]
    jid = jobs.start_job("test-ranges", lambda upd: len(ingest.yt_download_ranges(YOUTUBE, ranges, out_dir, upd)))
    assert started.wait(5)
    jobs.cancel_job(jid)
    job = wait_job(jid, 10)
    assert job["status"] == "cancelled", job
    # Partial range files stay in the caller-owned work dir, which the callers remove (TemporaryDirectory).
