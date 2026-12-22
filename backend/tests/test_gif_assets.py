"""Animated GIF assets become looping, silent video assets; static images are unchanged."""
import subprocess
import uuid

import pytest

from app import config, db, ingest
from app.ffmpeg_utils import ffbin, probe
from conftest import wait_job

pytestmark = pytest.mark.skipif(not ffbin("ffmpeg"), reason="ffmpeg not available")


def make(path, args):
    subprocess.run([ffbin("ffmpeg"), "-v", "error", "-y", *args, str(path)], check=True)
    return path


@pytest.fixture
def gif(storage):
    config.IMPORTS.mkdir(parents=True, exist_ok=True)
    return make(config.IMPORTS / f"t_{uuid.uuid4().hex[:6]}.gif", ["-f", "lavfi", "-i", "testsrc=size=64x48:rate=10:duration=1"])


def noop(p=None, m=None):
    pass


def test_gif_is_an_allowed_upload_but_not_a_still_image():
    assert ".gif" in config.ALLOWED_EXT and ".gif" not in config.IMAGE_EXT


def test_animated_gif_registers_as_a_silent_video_with_duration(gif):
    aid = ingest.register_asset("movimiento", gif, "upload", None, noop)["asset_id"]
    row = db.one("SELECT * FROM assets WHERE id=?", (aid,))
    assert row["kind"] == "video" and row["has_audio"] == 0
    assert 800 <= row["duration_ms"] <= 1300
    assert (row["width"], row["height"]) == (64, 48)
    assert row["path"].endswith(".webm") and row["proxy_path"] == row["path"]
    assert probe(row["path"])["vcodec"] == "vp9"
    assert not gif.exists()                                  # the owned upload was replaced by the converted file


def test_transparent_gif_keeps_its_alpha(storage):
    src = make(config.IMPORTS / f"alpha_{uuid.uuid4().hex[:6]}.gif",
               ["-f", "lavfi", "-i", "color=c=red@0.0:size=32x32:rate=5:duration=1,format=rgba",
                "-vf", "format=rgba,drawbox=x=8:y=8:w=16:h=16:color=blue:t=fill", "-gifflags", "+transdiff"])
    aid = ingest.register_asset("alpha", src, "upload", None, noop)["asset_id"]
    path = db.one("SELECT path FROM assets WHERE id=?", (aid,))["path"]
    out = subprocess.run([ffbin("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries", "stream_tags=alpha_mode",
                          "-of", "default=nw=1:nk=1", path], capture_output=True, text=True).stdout.strip()
    assert out == "1"


def test_single_frame_gif_becomes_a_still_image(storage):
    src = make(config.IMPORTS / f"still_{uuid.uuid4().hex[:6]}.gif", ["-f", "lavfi", "-i", "color=c=red:size=20x10", "-frames:v", "1"])
    aid = ingest.register_asset("fijo", src, "upload", None, noop)["asset_id"]
    row = db.one("SELECT * FROM assets WHERE id=?", (aid,))
    assert row["kind"] == "image" and row["duration_ms"] == 5000 and (row["width"], row["height"]) == (20, 10)
    assert row["path"].endswith(".png")


def test_png_stays_a_plain_image(storage):
    src = make(config.IMPORTS / f"p_{uuid.uuid4().hex[:6]}.png", ["-f", "lavfi", "-i", "color=c=green:size=12x6", "-frames:v", "1"])
    aid = ingest.register_asset("png", src, "upload", None, noop)["asset_id"]
    row = db.one("SELECT * FROM assets WHERE id=?", (aid,))
    assert row["kind"] == "image" and row["path"] == str(src) and row["duration_ms"] == 5000


def test_failed_conversion_leaves_no_asset_or_files(storage):
    src = config.IMPORTS / f"broken_{uuid.uuid4().hex[:6]}.gif"
    src.write_bytes(b"GIF89a not really a gif")
    before = set(config.IMPORTS.iterdir())
    with pytest.raises(Exception):
        ingest.register_asset("roto", src, "upload", None, noop)
    assert set(config.IMPORTS.iterdir()) <= before - {src} | set()  # nothing new left behind (the bad upload is discarded)
    assert db.one("SELECT id FROM assets WHERE name='roto'") is None


def test_gif_upload_route_accepts_gif_files(client, gif):
    data = gif.read_bytes()
    import io
    r = client.post("/api/assets/upload", data={"file": (io.BytesIO(data), "loop.gif")}, content_type="multipart/form-data")
    assert r.status_code == 200
    job = wait_job(r.get_json()["job_id"], timeout=30)
    assert job["status"] == "done", job["error"]


def test_animated_webp_detection():
    riff = lambda flags: b"RIFF" + (30).to_bytes(4, "little") + b"WEBPVP8X" + (10).to_bytes(4, "little") + bytes([flags]) + b"\0" * 20
    assert ingest.is_animated_webp_bytes(riff(0x02)) is True
    assert ingest.is_animated_webp_bytes(riff(0x10)) is False
    assert ingest.is_animated_webp_bytes(b"RIFF\0\0\0\0WEBPVP8 abc") is False
    assert ingest.is_animated_webp_bytes(b"") is False


def _gif_project(asset_id, dur):
    clip = {"id": "g", "track": "v1", "type": "video", "asset": asset_id, "start": 0, "dur": dur, "in": 0, "speed": 1,
            "x": .5, "y": .5, "scale": 1, "fit": "fit"}
    return {"aspect": "1:1", "fps": 10, "tracks": [{"id": "v1", "kind": "video"}], "clips": [clip]}


def test_animated_gif_clip_loops_for_its_whole_length_in_the_export(gif, tmp_path):
    from app import timeline_render as tr
    aid = ingest.register_asset("movimiento", gif, "upload", None, noop)["asset_id"]
    row = dict(db.one("SELECT * FROM assets WHERE id=?", (aid,)))
    inputs = tr.build_command(_gif_project(aid, 3), {aid: row}, 120, 120, 10)[0]
    i = inputs.index(row["path"])
    assert inputs[i - 1] == "-i" and "-stream_loop" in inputs[:i] and inputs[inputs.index("-stream_loop") + 1] == "-1"
    out = tmp_path / "loop.mp4"
    tr.render_project(_gif_project(aid, 3), {aid: row}, {"resolution": "480", "fps": 10}, noop, out)
    assert probe(out)["duration_ms"] >= 2800


def test_plain_video_clip_does_not_loop(tmp_path, storage):
    from app import timeline_render as tr
    src = make(tmp_path / "plain.mp4", ["-f", "lavfi", "-i", "testsrc=size=64x48:rate=10:duration=4"])
    row = {"path": str(src), "width": 64, "height": 48, "has_audio": 0, "duration_ms": 4000, "name": "p", "kind": "video"}
    assert "-stream_loop" not in tr.build_command(_gif_project(1, 3), {1: row}, 120, 120, 10)[0]
