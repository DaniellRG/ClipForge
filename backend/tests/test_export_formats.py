"""Export formats (S8): encoder detection, option validation, FFmpeg arguments and the export endpoint."""
import os
import subprocess
from pathlib import Path

import pytest

from app import db, encoders, main, timeline_render

from conftest import wait_job

LISTING = """Encoders:
 V..... = Video
 A..... = Audio
 S..... = Subtitle
 .F.... = Frame-level multithreading
 ------
 V....D libx264              libx264 H.264 / AVC / MPEG-4 AVC / MPEG-4 part 10 (codec h264)
 V....D libx265              libx265 H.265 / HEVC (codec hevc)
 V....D libsvtav1            SVT-AV1(Scalable Video Technology for AV1) encoder (codec av1)
 V....D hevc_nvenc           NVIDIA NVENC hevc encoder (codec hevc)
 V....D av1_qsv              AV1 (Intel Quick Sync Video acceleration) (codec av1)
 V....D h264_amf             AMD AMF H.264 Encoder (codec h264)
 A....D aac                  AAC (Advanced Audio Coding)
"""


def _done(stdout="", code=0):
    return subprocess.CompletedProcess([], code, stdout, "")


@pytest.fixture
def fake_ffmpeg(monkeypatch):
    """Detection with a fake FFmpeg: hevc_nvenc fails its test encode, av1_qsv and h264_amf pass."""
    calls = []
    works = {"hevc_nvenc": False, "av1_qsv": True, "h264_amf": True}

    def run(cmd, text=True):
        calls.append(cmd)
        if "-encoders" in cmd:
            return _done(LISTING)
        return _done(code=0 if works.get(cmd[cmd.index("-c:v") + 1]) else 1)
    encoders.reset_cache()
    monkeypatch.setattr(encoders, "ffbin", lambda name: "ffmpeg")
    monkeypatch.setattr(encoders, "run_capture", run)
    yield calls
    encoders.reset_cache()


def test_parse_encoder_list_reads_only_video_encoders():
    names = encoders.parse_encoder_list(LISTING)
    assert {"libx264", "libx265", "libsvtav1", "hevc_nvenc", "av1_qsv", "h264_amf"} <= names
    assert "aac" not in names and "=" not in names


def test_codecs_offered_follow_what_this_ffmpeg_has(fake_ffmpeg):
    opts = {o["id"]: o for o in encoders.codec_options()}
    assert list(opts) == ["h264", "hevc", "av1"]
    assert opts["hevc"]["software"] == "libx265" and opts["av1"]["software"] == "libsvtav1"
    assert all(o["label"] and o["note"] for o in opts.values())


def test_hardware_encoder_that_fails_its_test_encode_is_not_offered(fake_ffmpeg):
    opts = {o["id"]: o for o in encoders.codec_options()}
    assert opts["hevc"]["hardware"] is None                      # listed by FFmpeg but the test encode failed
    assert opts["av1"]["hardware"] == "av1_qsv" and opts["h264"]["hardware"] == "h264_amf"
    test = next(c for c in fake_ffmpeg if "hevc_nvenc" in c)
    assert "lavfi" in test and test[-3:] == ["-f", "null", "-"] and any(a.startswith("color=") for a in test)


def test_detection_runs_once_per_process(fake_ffmpeg):
    encoders.codec_options()
    n = len(fake_ffmpeg)
    encoders.codec_options()
    assert len(fake_ffmpeg) == n


def test_codec_without_any_encoder_is_hidden(monkeypatch):
    encoders.reset_cache()
    monkeypatch.setattr(encoders, "ffbin", lambda name: "ffmpeg")
    monkeypatch.setattr(encoders, "run_capture", lambda cmd, text=True: _done(" V....D libx264  H.264\n"))
    assert [o["id"] for o in encoders.codec_options()] == ["h264"]
    encoders.reset_cache()


def test_av1_falls_back_to_libaom_when_svt_is_missing(monkeypatch):
    encoders.reset_cache()
    monkeypatch.setattr(encoders, "ffbin", lambda name: "ffmpeg")
    monkeypatch.setattr(encoders, "run_capture", lambda cmd, text=True: _done(" V....D libaom-av1  libaom AV1\n"))
    assert encoders.video_args("av1", "media")[:2] == ["-c:v", "libaom-av1"]
    encoders.reset_cache()


def test_ffmpeg_missing_or_failing_hides_everything_but_h264(monkeypatch):
    encoders.reset_cache()
    monkeypatch.setattr(encoders, "ffbin", lambda name: None)
    assert [o["id"] for o in encoders.codec_options()] == ["h264"]
    encoders.reset_cache()


# ---- arguments ----
def test_h264_arguments_are_unchanged():
    assert encoders.video_args("h264", "alta") == ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p"]
    assert encoders.video_args("h264", "ligera") == ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "28", "-pix_fmt", "yuv420p"]
    assert encoders.video_args("h264", "unknown") == encoders.video_args("h264", "alta")


def test_hevc_uses_x265_with_the_apple_tag(fake_ffmpeg):
    a = encoders.video_args("hevc", "media")
    assert a[:2] == ["-c:v", "libx265"] and a[a.index("-tag:v") + 1] == "hvc1" and "-crf" in a and a[a.index("-pix_fmt") + 1] == "yuv420p"


def test_av1_uses_svt(fake_ffmpeg):
    a = encoders.video_args("av1", "alta")
    assert a[:2] == ["-c:v", "libsvtav1"] and "-crf" in a and "-tag:v" not in a


def test_hardware_request_uses_a_working_hardware_encoder_else_software(fake_ffmpeg):
    assert encoders.video_args("av1", "media", hardware=True)[:2] == ["-c:v", "av1_qsv"]
    assert encoders.video_args("hevc", "media", hardware=True)[:2] == ["-c:v", "libx265"]      # nvenc failed its test encode


def test_codec_missing_from_ffmpeg_raises_a_spanish_error(monkeypatch):
    encoders.reset_cache()
    monkeypatch.setattr(encoders, "ffbin", lambda name: "ffmpeg")
    monkeypatch.setattr(encoders, "run_capture", lambda cmd, text=True: _done(" V....D libx264  H.264\n"))
    with pytest.raises(ValueError, match="Tu FFmpeg no incluye"):
        encoders.video_args("hevc", "alta")
    encoders.reset_cache()


# ---- validation ----
@pytest.mark.parametrize("opts", [{"codec": "vp9"}, {"codec": 5}, {"resolution": "999"}, {"resolution": "1080; rm"},
                                  {"fps": "abc"}, {"fps": 61}, {"fps": 0}, {"fps": 29.5}, {"fps": True}, {"hardware": "yes"}])
def test_invalid_options_are_rejected(opts):
    with pytest.raises(ValueError):
        encoders.validate_export_options(opts)


def test_valid_options_are_normalized():
    assert encoders.validate_export_options({"codec": "hevc", "resolution": 2160, "fps": "60", "hardware": True, "quality": "high"}) == \
        {"codec": "hevc", "resolution": "2160", "fps": 60, "hardware": True}
    assert encoders.validate_export_options({}) == {}


# ---- render_project wiring ----
SHAPE_PROJECT = {"aspect": "9:16", "fps": 30, "tracks": [{"id": "v1", "kind": "video"}],
                 "clips": [{"id": "s", "track": "v1", "type": "shape", "start": 0, "dur": 1, "x": .5, "y": .5, "scale": 1,
                            "shape": {"w": .5, "h": .1, "color": "#ffffff"}}]}


@pytest.fixture
def ffmpeg_args(monkeypatch):
    captured = []
    monkeypatch.setattr(timeline_render, "run_ffmpeg", lambda args, *a, **k: captured.append(args))
    return captured


def _render(tmp_path, opts):
    return timeline_render.render_project(SHAPE_PROJECT, {}, opts, lambda *_: None, tmp_path / "o.mp4")


def test_default_export_args_are_the_h264_ones(tmp_path, ffmpeg_args):
    _render(tmp_path, {"resolution": "1080", "fps": 30, "quality": "alta"})
    a = ffmpeg_args[0]
    assert a[a.index("-c:v"):a.index("-pix_fmt") + 2] == ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p"]
    assert "-tag:v" not in a


def test_hevc_4k_60_export_arguments(tmp_path, ffmpeg_args, fake_ffmpeg):
    r = _render(tmp_path, {"resolution": "2160", "fps": 60, "quality": "media", "codec": "hevc"})
    a = ffmpeg_args[0]
    assert (r["width"], r["height"], r["fps"]) == (2160, 3840, 60)
    assert a[a.index("-c:v") + 1] == "libx265" and a[a.index("-tag:v") + 1] == "hvc1" and a[a.index("-r") + 1] == "60"


def test_av1_export_arguments(tmp_path, ffmpeg_args, fake_ffmpeg):
    _render(tmp_path, {"resolution": "1080", "fps": 30, "quality": "ligera", "codec": "av1"})
    assert ffmpeg_args[0][ffmpeg_args[0].index("-c:v") + 1] == "libsvtav1"


# ---- endpoint ----
@pytest.fixture
def pid():
    return db.ex("INSERT INTO projects(name,data) VALUES(?,?)", ("P", "{}"))


@pytest.fixture
def fake_render(monkeypatch):
    calls = []

    def render(proj, assets, opts, upd, out_path):
        calls.append(opts)
        out_path.write_bytes(b"x")
        return {"width": 2, "height": 2, "fps": 30, "duration_ms": 1000, "warning": None}
    monkeypatch.setattr(main, "render_project", render)
    return calls


def test_encoders_endpoint_lists_codecs(client, fake_ffmpeg):
    r = client.get("/api/encoders")
    assert r.status_code == 200
    body = r.get_json()
    assert [c["id"] for c in body["codecs"]] == ["h264", "hevc", "av1"]
    assert body["codecs"][2]["hardware"] == "av1_qsv" and body["codecs"][1]["hardware"] is None
    assert body["codecs"][1]["label"] == "HEVC (H.265)"


def test_encoders_endpoint_refuses_foreign_hosts(client, fake_ffmpeg):
    assert client.get("/api/encoders", headers={"Host": "evil.example"}).status_code == 403


@pytest.mark.parametrize("body", [{"codec": "vp9"}, {"resolution": "9999"}, {"fps": "fast"}, {"fps": 240}, {"hardware": "si"}])
def test_export_rejects_bad_values_with_a_message(client, pid, fake_render, body):
    r = client.post(f"/api/projects/{pid}/export", json={"data": {"clips": [{"id": "a"}]}, **body})
    assert r.status_code == 400 and r.get_json()["error"]
    assert fake_render == []


def test_export_passes_valid_options_to_the_renderer(client, pid, fake_render):
    r = client.post(f"/api/projects/{pid}/export", json={"data": {"clips": [{"id": "a"}]}, "codec": "hevc", "resolution": "2160", "fps": "60", "quality": "media"})
    assert r.status_code == 200
    assert wait_job(r.get_json()["job_id"])["status"] == "done"
    assert fake_render[0]["codec"] == "hevc" and fake_render[0]["resolution"] == "2160" and fake_render[0]["fps"] == 60


def test_export_without_a_codec_still_works(client, pid, fake_render):
    r = client.post(f"/api/projects/{pid}/export", json={"data": {"clips": [{"id": "a"}]}, "resolution": "720", "fps": "30", "quality": "high"})
    assert r.status_code == 200
    assert wait_job(r.get_json()["job_id"])["status"] == "done"
    assert "codec" not in fake_render[0]


def test_the_15_second_preview_always_uses_h264(client, pid, fake_render):
    project = {"aspect": "9:16", "fps": 30, "tracks": [], "clips": [{"id": "a", "type": "video", "start": 0, "dur": 20}]}
    r = client.post(f"/api/projects/{pid}/preview", json={"data": project, "codec": "av1", "hardware": True})
    assert wait_job(r.get_json()["job_id"])["status"] == "done"
    assert fake_render[0].get("codec", "h264") == "h264" and not fake_render[0].get("hardware")


@pytest.mark.parametrize("mode, expected", [("auto", "h264_amf"), ("gpu", "h264_amf"), ("cpu", "libx264")])
def test_encoder_mode(fake_ffmpeg, ffmpeg_args, tmp_path, mode, expected):
    result = _render(tmp_path, {"encoderMode": mode})
    assert result["encoder"] == expected
    assert ffmpeg_args[0][ffmpeg_args[0].index("-c:v") + 1] == expected


def test_missing_gpu(fake_ffmpeg, ffmpeg_args, tmp_path):
    with pytest.raises(ValueError, match="GPU.*CPU"):
        _render(tmp_path, {"codec": "hevc", "encoderMode": "gpu"})
    assert not ffmpeg_args
    result = _render(tmp_path, {"codec": "hevc", "encoderMode": "auto"})
    assert result["encoder"] == "libx265" and "CPU" in result["warning"]


def test_amf_runtime_failure(fake_ffmpeg, monkeypatch, tmp_path):
    attempts = []

    def run(args, *a, **kw):
        attempts.append(args[args.index("-c:v") + 1])
        if attempts[-1] == "h264_amf":
            raise RuntimeError("FFmpeg: [h264_amf] Error opening encoder")

    monkeypatch.setattr(timeline_render, "run_ffmpeg", run)
    with pytest.raises(RuntimeError, match="GPU.*CPU"):
        _render(tmp_path, {"encoderMode": "gpu"})
    assert attempts == ["h264_amf"]
    result = _render(tmp_path, {"encoderMode": "auto"})
    assert attempts == ["h264_amf", "h264_amf", "libx264"]
    assert result["encoder"] == "libx264" and "CPU" in result["warning"]


def test_invalid_encoder_mode():
    with pytest.raises(ValueError):
        encoders.validate_export_options({"encoderMode": "unknown"})


def test_auto_does_not_retry_output_errors(fake_ffmpeg, monkeypatch, tmp_path):
    attempts = []

    def run(args, *a, **kw):
        attempts.append(args)
        raise RuntimeError("[vost#0:0/h264_amf] Error writing trailer: No space left on device")

    monkeypatch.setattr(timeline_render, "run_ffmpeg", run)
    with pytest.raises(RuntimeError, match="No space"):
        _render(tmp_path, {"encoderMode": "auto"})
    assert len(attempts) == 1


def test_gpu_only_build_has_no_cpu_fallback(fake_ffmpeg, monkeypatch, tmp_path, ffmpeg_args):
    monkeypatch.setattr(encoders, "available_encoders", lambda: {"h264_amf"})
    assert encoders.codec_options()[0]["software"] is None
    with pytest.raises(ValueError, match="CPU"):
        _render(tmp_path, {"encoderMode": "cpu"})
    assert not ffmpeg_args


@pytest.fixture
def vaapi(fake_ffmpeg, monkeypatch):
    probes = []
    monkeypatch.setattr(encoders, 'can_access', lambda node: True)
    monkeypatch.setattr(encoders, "LINUX", True)
    monkeypatch.setattr(encoders, "render_nodes", lambda: ["/dev/dri/renderD128", "/dev/dri/renderD130"])
    monkeypatch.setattr(encoders, "available_encoders", lambda: {
        "libx264", "libx265", "libsvtav1", "h264_vaapi", "hevc_vaapi", "av1_vaapi"})

    def probe(cmd):
        probes.append(cmd)
        return _done(code=int("/dev/dri/renderD130" not in cmd))

    monkeypatch.setattr(encoders, "run_capture", probe)
    return probes


@pytest.mark.parametrize("codec", ["h264", "hevc", "av1"])
def test_vaapi_selected_node_and_upload(vaapi, monkeypatch, tmp_path, codec):
    def run(args, *a, cwd):
        graph = (Path(cwd) / "graph.txt").read_text()
        assert args[:2] == ["-vaapi_device", "/dev/dri/renderD130"]
        assert args[args.index("-map") + 1] == "[uploaded]"
        assert graph.endswith("[vout]format=nv12,hwupload[uploaded]")
        assert "yuv420p" not in args and "aac" in args
        assert ("hvc1" in args) == (codec == "hevc")
        assert args[args.index("-c:v"):args.index("-global_quality")+2] == [
            "-c:v", codec + "_vaapi", "-rc_mode", "CQP", "-global_quality", "23"]

    monkeypatch.setattr(timeline_render, "run_ffmpeg", run)
    result = _render(tmp_path, {"encoderMode": "gpu", "codec": codec})
    assert result["encoder"] == codec + "_vaapi"
    assert len(vaapi) == 2
    assert "format=nv12,hwupload" in vaapi[1] and codec + "_vaapi" in vaapi[1]


@pytest.mark.parametrize("case", ["windows", "absent", "denied", "unsupported", "probe"])
def test_vaapi_unavailable(vaapi, monkeypatch, ffmpeg_args, tmp_path, case):
    if case == "windows":
        monkeypatch.setattr(encoders, "LINUX", False)
    if case == "absent":
        monkeypatch.setattr(encoders, "render_nodes", lambda: [])
    if case == "denied":
        monkeypatch.setattr(encoders, "can_access", lambda node: False)
    if case == "unsupported":
        monkeypatch.setattr(encoders, "available_encoders", lambda: {"libx264", "av1_vaapi"})
    if case == "probe":
        monkeypatch.setattr(encoders, "render_nodes", lambda: ["/dev/dri/renderD128"])
    with pytest.raises(ValueError, match="GPU"):
        _render(tmp_path, {"encoderMode": "gpu"})
    assert _render(tmp_path, {"encoderMode": "auto"})["encoder"] == "libx264"
    assert len(vaapi) == int(case == "probe")


def test_vaapi_runtime_failure_restores_cpu_graph(vaapi, monkeypatch, tmp_path):
    attempts = []

    def run(args, *a, cwd):
        attempts.append(args)
        if "-vaapi_device" in args:
            raise RuntimeError("Device creation failed: Permission denied")
        assert "hwupload" not in (Path(cwd) / "graph.txt").read_text()
        assert "[vout]" in args and "libx264" in args

    monkeypatch.setattr(timeline_render, "run_ffmpeg", run)
    with pytest.raises(RuntimeError, match="GPU.*CPU"):
        _render(tmp_path, {"encoderMode": "gpu"})
    assert len(attempts) == 1
    assert _render(tmp_path, {"encoderMode": "auto"})["encoder"] == "libx264"
    assert len(attempts) == 3


@pytest.mark.skipif(not encoders.LINUX or os.getenv("CLIPFORGE_TEST_VAAPI") != "1",
                    reason="Opt in on Linux with a VAAPI render node")
def test_real_vaapi_export(monkeypatch, tmp_path):
    encoders.reset_cache()
    supported = []
    for codec in encoders.CODECS:
        name = codec + "_vaapi"
        monkeypatch.setitem(encoders.HARDWARE, codec, (name,))
        if not encoders.hardware_encoder(codec):
            continue
        result = _render(tmp_path, {"codec": codec, "encoderMode": "gpu", "resolution": "480"})
        assert result["encoder"] == name
        subprocess.run([encoders.ffbin("ffmpeg"), "-v", "error", "-xerror", "-i",
                        str(tmp_path / "o.mp4"), "-f", "null", "-"], check=True)
        supported.append((name, encoders.vaapi_device(name)))
    assert supported, "No accessible VAAPI encoder passed the probe"
    print(supported)
