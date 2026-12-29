"""Thumbnail maker: the best three frames of a clip, and a PNG with the title over the chosen one."""
import subprocess

import numpy as np
import pytest

from app import db, main, thumbnail
from app.ffmpeg_utils import require_tool


def _s(t, sharp=.5, face=0., color=.5, motion=.2, mean=120, std=50):
    return {"t": t, "sharp": sharp, "face": face, "color": color, "motion": motion, "mean": mean, "std": std}


def test_rank_prefers_sharp_frames_with_a_big_face():
    samples = [_s(0, sharp=.2), _s(10, sharp=.9, face=.12), _s(20, sharp=.9), _s(30, sharp=.3, face=.2)]
    best = thumbnail.rank(samples, span=40)
    assert [s["t"] for s in best][0] == 10 and len(best) == 3


def test_rank_skips_black_and_flat_frames():
    samples = [_s(0, sharp=1, mean=8), _s(10, sharp=1, std=6), _s(20, sharp=.4), _s(30, sharp=.3), _s(40, sharp=.2)]
    assert [s["t"] for s in thumbnail.rank(samples, span=50)] == [20, 30, 40]


def test_rank_spreads_the_picks_over_the_clip():
    samples = [_s(10, sharp=.95), _s(10.5, sharp=.94), _s(11, sharp=.93), _s(40, sharp=.5), _s(70, sharp=.4)]
    assert sorted(s["t"] for s in thumbnail.rank(samples, span=80)) == [10, 40, 70]


def test_measure_tells_a_sharp_frame_from_a_blurred_one():
    rng = np.random.default_rng(2)
    sharp = rng.integers(0, 255, (180, 320, 3), dtype=np.uint8)
    import cv2
    blurred = cv2.GaussianBlur(sharp, (15, 15), 6)
    a, b = thumbnail.measure(sharp, [], None), thumbnail.measure(blurred, [], None)
    assert a["sharp_raw"] > 5 * b["sharp_raw"]
    face = thumbnail.measure(sharp, [(100, 40, 64, 80)], blurred)
    assert abs(face["face"] - 64 * 80 / (320 * 180)) < 1e-6 and face["face_box"] == [100 / 320, 40 / 180, 64 / 320, 80 / 180]
    assert face["motion"] > 0


@pytest.fixture
def src(tmp_path):
    p = tmp_path / "clip.mp4"
    subprocess.run([require_tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=6",
                    "-pix_fmt", "yuv420p", str(p)], check=True)
    return p


def _png_size(path):
    b = path.read_bytes()
    assert b[:8] == b"\x89PNG\r\n\x1a\n"
    return int.from_bytes(b[16:20], "big"), int.from_bytes(b[20:24], "big")


@pytest.mark.parametrize("size, dims", [("h", (1280, 720)), ("v", (1080, 1920))])
def test_render_makes_a_png_of_the_right_size_with_the_title(src, tmp_path, size, dims):
    out, bare = tmp_path / "t.png", tmp_path / "bare.png"
    thumbnail.render(str(src), 1280, 720, 2.0, "Esto es increíble", {"color": "#FFD400", "style": "impacto"}, size, None, out)
    thumbnail.render(str(src), 1280, 720, 2.0, "", {"color": "#FFD400", "style": "impacto"}, size, None, bare)
    assert _png_size(out) == dims and _png_size(bare) == dims
    assert out.read_bytes() != bare.read_bytes()


def test_vertical_crop_centres_on_the_face():
    x, y, w, h = thumbnail.crop_box(1920, 1080, 1080 / 1920, [.8, .3, .1, .2])
    assert (w, h) == (608, 1080) and y == 0 and x == 1920 - 608      # face near the right edge: crop pinned there
    x2, _, _, _ = thumbnail.crop_box(1920, 1080, 1080 / 1920, None)
    assert x2 == (1920 - 608) // 2


@pytest.fixture
def client():
    return main.app.test_client()


def _asset(src):
    return db.ex("INSERT INTO assets(name,kind,path,duration_ms,width,height,has_audio) VALUES('c','video',?,6000,1280,720,0)", (str(src),))


def test_candidates_endpoint_returns_three_frames_with_previews(client, src):
    aid = _asset(src)
    r = client.post(f"/api/assets/{aid}/thumb-candidates", json={"start": 0, "end": 6})
    assert r.status_code == 200
    frames = r.get_json()["frames"]
    assert len(frames) == 3 and all(0 <= f["t"] <= 6 and f["img"].startswith("data:image/jpeg;base64,") for f in frames)


def test_thumbnail_endpoint_gives_a_png_download(client, src):
    aid = _asset(src)
    r = client.post(f"/api/assets/{aid}/thumbnail", json={"t": 2, "title": "Hola", "color": "#ffffff", "style": "caja", "size": "h"})
    assert r.status_code == 200
    body = r.get_json()
    d = client.get(f"/api/thumbnails/{body['token']}/download")
    assert d.status_code == 200 and d.mimetype == "image/png" and d.data[:4] == b"\x89PNG"
    assert body["name"].endswith(".png") and "attachment" in d.headers["Content-Disposition"]


@pytest.mark.parametrize("payload, word", [({"t": 99, "size": "h"}, "instante"), ({"t": 1, "size": "x"}, "tamaño"),
                                           ({"t": 1, "size": "h", "style": "raro"}, "estilo"), ({"t": 1, "size": "h", "color": "red"}, "color"),
                                           ({"t": 1, "size": "h", "title": "x" * 121}, "título")])
def test_thumbnail_endpoint_rejects_bad_input(client, src, payload, word):
    aid = _asset(src)
    r = client.post(f"/api/assets/{aid}/thumbnail", json=payload)
    assert r.status_code == 400 and word in r.get_json()["error"]


def test_unknown_thumbnail_token_is_404(client):
    assert client.get("/api/thumbnails/../etc/download").status_code == 404
    assert client.get("/api/thumbnails/abcdef123456/download").status_code == 404
