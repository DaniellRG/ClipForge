"""Face analysis reads the video in order instead of seeking for every sample."""
import math
import types

import cv2
import numpy as np
import pytest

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
    """The real cv2 with a fake video and the Haar path (no YuNet), so detections are predictable."""
    real = {k: getattr(cv2, k) for k in dir(cv2) if not k.startswith("_") and k != "FaceDetectorYN"}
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


# ---- YuNet faces and scene cuts ----
class FakeYuNet:
    """Stands in for cv2.FaceDetectorYN: one face, seen from the side, that Haar would miss."""
    seen = []

    @staticmethod
    def create(model, config, size, *a):
        assert model.endswith("face_detection_yunet_2023mar.onnx")
        return FakeYuNet()

    def detect(self, img):
        FakeYuNet.seen.append(img.shape)
        return 1, np.array([[300, 80, 60, 70] + [0] * 10 + [0.9]], np.float32)


class NoFaceCascade(FakeCascade):
    def detectMultiScale(self, img, *a, **k):
        return []


def _cv2_with(**over):
    real = {k: getattr(cv2, k) for k in dir(cv2) if not k.startswith("_")}
    return lambda: types.SimpleNamespace(**{**real, "VideoCapture": FakeCapture, "CascadeClassifier": NoFaceCascade,
                                           "imwrite": lambda *a: True, **over})


def test_yunet_finds_the_faces_on_colour_frames(monkeypatch, tmp_path):
    FakeYuNet.seen = []
    monkeypatch.setattr(faces, "load_cv2", _cv2_with(FaceDetectorYN=FakeYuNet))
    monkeypatch.setattr(faces, "THUMBS", tmp_path)
    data = faces.analyze("clip.mp4", 0, 2, 1)
    [person] = data["persons"]
    assert person["cx"] == pytest.approx(330 / 480, abs=1e-3)
    assert FakeYuNet.seen and all(shape == (270, 480, 3) for shape in FakeYuNet.seen)


def test_haar_is_the_fallback_when_yunet_cannot_start(monkeypatch, tmp_path):
    class Broken:
        @staticmethod
        def create(*a):
            raise RuntimeError("no dnn")
    monkeypatch.setattr(faces, "load_cv2", _cv2_with(FaceDetectorYN=Broken, CascadeClassifier=FakeCascade))
    monkeypatch.setattr(faces, "THUMBS", tmp_path)
    assert len(faces.analyze("clip.mp4", 0, 2, 1)["persons"]) == 1


def test_the_bundled_yunet_model_loads_and_reads_an_empty_frame():
    detect = faces._face_detector(cv2, (480, 270))
    assert detect(np.zeros((270, 480, 3), np.uint8), np.zeros((270, 480), np.uint8)) == []


class TwoShots(FakeCapture):
    def _frame(self, k):                     # a dark shot, then a bright one at 5 s
        return np.full((H, W, 3), 40 if k < 125 else 210, np.uint8)


def test_analysis_reports_scene_cuts_and_the_speaker_camera_jumps_there(monkeypatch, tmp_path):
    monkeypatch.setattr(faces, "load_cv2", _cv2_with(VideoCapture=TwoShots, CascadeClassifier=FakeCascade))
    monkeypatch.setattr(faces, "THUMBS", tmp_path)
    data = faces.analyze("clip.mp4", 0, 10, 1)
    assert data["cuts"] == [20]
    data["persons"] = [{"cx": 0.2, "s": [[i, 0.2 if i < 20 else 0.8, 0.5, 0.1, 1.0] for i in range(40)]}]
    keys = faces.keyframes(data, "person", 0, 10)
    jumps = [(a, b) for a, b in zip(keys, keys[1:]) if b[0] - a[0] <= 0.05 and abs(b[1] - a[1]) > 0.3]
    assert len(jumps) == 1 and jumps[0][1] == (5.0, 0.8)
