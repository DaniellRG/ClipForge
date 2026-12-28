"""Face analysis reads the video in order instead of seeking for every sample."""
import math
import types

import cv2
import numpy as np

from app import faces

FPS, FRAMES, W, H = 25.0, 250, 640, 360


class FakeCapture:
    """A 25 fps clip whose frame k is a flat image with brightness k."""
    def __init__(self, path):
        self.pos, self.seeks = 0, 0
        FakeCapture.last = self

    def isOpened(self):
        return True

    nominal_fps = FPS       # what the container claims; frames are really FPS apart

    def get(self, prop):
        # Like OpenCV: after a grab, POS_MSEC is the grabbed frame's timestamp; after a seek, the next frame's.
        shown = self.cur if getattr(self, "cur", None) is not None and self.cur == self.pos - 1 else self.pos
        return {3: W, 4: H, 5: self.nominal_fps, cv2.CAP_PROP_POS_MSEC: shown * 1000 / FPS,
                cv2.CAP_PROP_POS_FRAMES: self.pos}.get(prop, 0)

    def set(self, prop, value):
        self.seeks += 1
        self.cur = None
        self.pos = math.ceil(value * FPS / 1000 - 1e-9) if prop == cv2.CAP_PROP_POS_MSEC else int(value)
        return True

    def _frame(self, k):
        return np.full((H, W, 3), k, np.uint8)

    def grab(self):
        if self.pos >= FRAMES:
            return False
        self.cur, self.pos = self.pos, self.pos + 1
        return True

    def retrieve(self):
        return True, self._frame(self.cur)

    def read(self):
        return (True, self._frame(self.cur)) if self.grab() else (False, None)

    def release(self):
        pass


class FakeCascade:
    def __init__(self, path):
        pass

    def empty(self):
        return False

    def detectMultiScale(self, img, *a, **k):
        return [(200, 60, 80, 80)]


def _fake_cv2():
    real = {k: getattr(cv2, k) for k in dir(cv2) if not k.startswith("_")}
    return types.SimpleNamespace(**{**real, "VideoCapture": FakeCapture, "CascadeClassifier": FakeCascade,
                                    "imwrite": lambda *a: True})


def test_analysis_reads_in_order_and_keeps_every_sample(monkeypatch, tmp_path):
    monkeypatch.setattr(faces, "load_cv2", _fake_cv2)
    monkeypatch.setattr(faces, "THUMBS", tmp_path)
    data = faces.analyze("clip.mp4", 0, 10, 1)
    assert FakeCapture.last.seeks <= 2, f"{FakeCapture.last.seeks} seeks for 40 samples"
    assert data["n"] == 40
    [person] = data["persons"]
    assert [s[0] for s in person["s"]] == list(range(40))
    # t+0.12 s is three frames later at 25 fps, so the mouth-area difference is exactly 3 levels.
    assert {s[4] for s in person["s"]} == {3.0}


def test_analysis_of_a_later_range_starts_there(monkeypatch, tmp_path):
    monkeypatch.setattr(faces, "load_cv2", _fake_cv2)
    monkeypatch.setattr(faces, "THUMBS", tmp_path)
    data = faces.analyze("clip.mp4", 4, 6, 1)
    assert data["n"] == 8
    assert {s[4] for s in data["persons"][0]["s"]} == {3.0}


def test_variable_frame_rate_video_keeps_samples_on_time(monkeypatch, tmp_path):
    """A phone clip that claims 60 fps but really has 25: timestamps, not the nominal rate, place the samples."""
    monkeypatch.setattr(faces, "load_cv2", _fake_cv2)
    monkeypatch.setattr(faces, "THUMBS", tmp_path)
    monkeypatch.setattr(FakeCapture, "nominal_fps", 60.0)
    data = faces.analyze("clip.mp4", 0, 9, 1)
    [person] = data["persons"]
    assert [s[0] for s in person["s"]] == list(range(36))
    assert {s[4] for s in person["s"]} == {3.0}
