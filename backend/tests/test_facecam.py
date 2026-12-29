"""Facecam detection for the streamer layout: a still rectangle with a face, over a game that moves."""
import numpy as np
import pytest

from app import facecam, main

W, H = 640, 360
CAM = (448, 16, 176, 132)   # x, y, w, h of the webcam box, top right corner


def _frames(n=10, cam=CAM, seed=1):
    rng = np.random.default_rng(seed)
    out = []
    for i in range(n):
        f = rng.integers(0, 255, (H, W, 3), dtype=np.uint8)                      # the game: different every frame
        x, y, w, h = cam
        inner = np.full((h, w, 3), 90, np.uint8)
        inner[:, :, 1] = np.linspace(60, 140, w, dtype=np.uint8)[None, :]           # the room behind the streamer
        f[y:y + h, x:x + w] = inner
        f[y:y + 3, x:x + w] = f[y + h - 3:y + h, x:x + w] = 255                    # the overlay's frame
        f[y:y + h, x:x + 3] = f[y:y + h, x + w - 3:x + w] = 255
        out.append(f)
    return out


def _faces(n=10, box=(510, 40, 50, 60)):
    return [[(box[0] + (i % 3) - 1, box[1] + (i % 2), box[2], box[3])] for i in range(n)]


def test_finds_the_webcam_box_from_its_still_frame():
    got = facecam.locate(_frames(), _faces())
    x, y, w, h = CAM
    assert got is not None
    assert abs(got["x"] * W - x) <= 6 and abs(got["y"] * H - y) <= 6
    assert abs(got["w"] * W - w) <= 10 and abs(got["h"] * H - h) <= 10


def test_no_face_means_no_facecam():
    assert facecam.locate(_frames(), [[] for _ in range(10)]) is None


def test_a_face_seen_only_now_and_then_is_not_a_facecam():
    faces = [[] for _ in range(10)]
    faces[3] = [(510, 40, 50, 60)]
    assert facecam.locate(_frames(), faces) is None


def test_a_face_that_fills_the_frame_is_a_camera_video_not_a_facecam():
    assert facecam.locate(_frames(), _faces(box=(200, 40, 260, 280))) is None


def test_without_a_drawn_frame_the_box_still_covers_the_face():
    rng = np.random.default_rng(3)
    frames = [rng.integers(0, 255, (H, W, 3), dtype=np.uint8) for _ in range(10)]
    got = facecam.locate(frames, _faces())
    assert got is not None
    fx, fy, fw, fh = 510, 40, 50, 60
    assert got["x"] * W <= fx and got["y"] * H <= fy
    assert (got["x"] + got["w"]) * W >= fx + fw and (got["y"] + got["h"]) * H >= fy + fh
    assert 0 <= got["x"] and 0 <= got["y"] and got["x"] + got["w"] <= 1 and got["y"] + got["h"] <= 1


@pytest.fixture
def client():
    return main.app.test_client()


def _asset(client, tmp_path, monkeypatch):
    from app import db
    p = tmp_path / "stream.mp4"
    p.write_bytes(b"x")
    aid = db.ex("INSERT INTO assets(name,kind,path,duration_ms,width,height,has_audio) VALUES('s','video',?,60000,1920,1080,1)", (str(p),))
    return aid


def test_endpoint_returns_the_box(client, tmp_path, monkeypatch):
    aid = _asset(client, tmp_path, monkeypatch)
    seen = {}
    def fake(path, start, end, w, h):
        seen.update(start=start, end=end, w=w, h=h)
        return {"x": .7, "y": .04, "w": .27, "h": .36}
    monkeypatch.setattr(facecam, "find", fake)
    r = client.post(f"/api/assets/{aid}/facecam", json={"start": 5, "end": 25})
    assert r.status_code == 200 and r.get_json() == {"box": {"x": .7, "y": .04, "w": .27, "h": .36}}
    assert seen == {"start": 5.0, "end": 25.0, "w": 1920, "h": 1080}


def test_endpoint_says_none_found(client, tmp_path, monkeypatch):
    aid = _asset(client, tmp_path, monkeypatch)
    monkeypatch.setattr(facecam, "find", lambda *a: None)
    assert client.post(f"/api/assets/{aid}/facecam", json={"start": 0, "end": 10}).get_json() == {"box": None}


def test_endpoint_rejects_a_bad_range(client, tmp_path, monkeypatch):
    aid = _asset(client, tmp_path, monkeypatch)
    r = client.post(f"/api/assets/{aid}/facecam", json={"start": 10, "end": 2})
    assert r.status_code == 400 and "tramo" in r.get_json()["error"]


def test_find_reads_a_real_video_and_locates_the_webcam(monkeypatch, tmp_path):
    # FFmpeg makes a moving game with a still framed box at the top right; the face detector is faked inside that box.
    import subprocess
    from app import faces
    from app.ffmpeg_utils import require_tool
    src = tmp_path / "stream.mp4"
    subprocess.run([require_tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=4",
                    "-vf", "drawbox=x=896:y=32:w=352:h=264:color=0x335577:t=fill,drawbox=x=896:y=32:w=352:h=264:color=white:t=6",
                    "-pix_fmt", "yuv420p", str(src)], check=True)
    monkeypatch.setattr(faces, "_face_detector", lambda cv2, size: lambda color, gray: [(510, 40, 50, 60)])
    got = facecam.find(str(src), 0, 4, 1280, 720)
    assert got is not None
    assert abs(got["x"] - 896 / 1280) < .02 and abs(got["y"] - 32 / 720) < .03
    assert abs(got["w"] - 352 / 1280) < .03 and abs(got["h"] - 264 / 720) < .04
