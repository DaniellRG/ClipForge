"""Local voice-over with Piper, run as a separate process (creator-tools S9). Piper itself is faked here: no network, no models."""
import shutil
import subprocess
from pathlib import Path

import pytest

from app import db, tts
from app.ffmpeg_utils import ffbin
from conftest import wait_job

VOICE = "es_AR-daniela-high"


@pytest.fixture(autouse=True)
def clean():
    db.ex("DELETE FROM assets WHERE source_type='tts'")
    shutil.rmtree(tts.VOICES, ignore_errors=True)
    yield
    shutil.rmtree(tts.VOICES, ignore_errors=True)


@pytest.fixture
def fake_piper(monkeypatch):
    """Pretend Piper is installed; record its command lines and produce real WAV/voice files."""
    calls = []

    def run(cmd, text=True):
        calls.append(cmd)
        if "piper_tts.download_voices" in cmd:
            d = Path(cmd[cmd.index("--download-dir") + 1]); d.mkdir(parents=True, exist_ok=True)
            (d / f"{cmd[3]}.onnx").write_text("x")
            (d / f"{cmd[3]}.onnx.json").write_text("{}")
        else:
            out = cmd[cmd.index("-f") + 1]
            subprocess.run([ffbin("ffmpeg"), "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=f=220:d=1.5", out], check=True)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(tts, "piper_available", lambda: True)
    monkeypatch.setattr(tts, "run_capture", run)
    return calls


def install_voice(voice=VOICE):
    tts.VOICES.mkdir(parents=True, exist_ok=True)
    for ext in (".onnx", ".onnx.json"):
        (tts.VOICES / f"{voice}{ext}").write_text("{}" if ext == ".onnx.json" else "x")


def test_voices_list_reports_spanish_voices_and_what_is_installed(client, fake_piper):
    install_voice()
    r = client.get("/api/tts/voices").get_json()
    assert r["available"] is True
    ids = [v["id"] for v in r["voices"]]
    assert ids == ["es_AR-daniela-high", "es_ES-davefx-medium", "es_MX-claude-high"]
    assert [v["installed"] for v in r["voices"]] == [True, False, False]
    assert all(v["label"] and v["size_mb"] > 0 for v in r["voices"])


def test_without_piper_the_list_says_unavailable_and_generation_explains_why(client, monkeypatch):
    monkeypatch.setattr(tts, "piper_available", lambda: False)
    assert client.get("/api/tts/voices").get_json()["available"] is False
    r = client.post("/api/tts", json={"text": "Hola", "voice": VOICE})
    assert r.status_code == 400
    assert "Piper" in r.get_json()["error"]


def test_download_runs_the_piper_downloader_into_the_voices_folder(client, fake_piper):
    r = client.post(f"/api/tts/voices/{VOICE}/download")
    assert wait_job(r.get_json()["job_id"])["status"] == "done"
    cmd = fake_piper[0]
    assert cmd[1:4] == ["-m", "piper_tts.download_voices", VOICE] and Path(cmd[cmd.index("--download-dir") + 1]) == tts.VOICES
    assert client.get("/api/tts/voices").get_json()["voices"][0]["installed"] is True


def test_unknown_voice_cannot_be_downloaded(client, fake_piper):
    r = client.post("/api/tts/voices/en_US-lessac-medium/download")
    assert r.status_code == 404 and r.get_json()["error"] == "Esa voz no está en la lista."


def test_generate_creates_an_audio_asset_from_the_text(client, fake_piper):
    install_voice()
    r = client.post("/api/tts", json={"text": "  Hola, bienvenidos al canal.  ", "voice": VOICE, "speed": 1.25})
    job = wait_job(r.get_json()["job_id"])
    assert job["status"] == "done"
    aid = client.get(f"/api/jobs/{job['id']}").get_json()["result"]["asset_id"]
    asset = db.one("SELECT * FROM assets WHERE id=?", (aid,))
    assert asset["kind"] == "audio" and asset["source_type"] == "tts" and asset["name"] == "Voz: Hola, bienvenidos al canal."
    assert 1400 <= asset["duration_ms"] <= 1600 and Path(asset["path"]).is_file()
    cmd = fake_piper[-1]
    assert cmd[1:3] == ["-m", "piper_tts"]
    assert Path(cmd[cmd.index("-m", 2) + 1]) == tts.VOICES / f"{VOICE}.onnx"
    assert float(cmd[cmd.index("--length-scale") + 1]) == pytest.approx(0.8)
    text_file = Path(cmd[cmd.index("-i") + 1])
    assert not text_file.exists()  # the temporary text file is removed


@pytest.mark.parametrize("body,msg", [
    ({"text": "   ", "voice": VOICE}, "Escribí el texto que querés escuchar."),
    ({"text": "x" * 5001, "voice": VOICE}, "El texto puede tener hasta 5000 caracteres."),
    ({"text": 5, "voice": VOICE}, "Escribí el texto que querés escuchar."),
    ({"text": "Hola", "voice": "nope"}, "Esa voz no está en la lista."),
    ({"text": "Hola", "voice": ["x"]}, "Esa voz no está en la lista."),
    ({"text": "Hola", "voice": {"a": 1}}, "Esa voz no está en la lista."),
    ({"text": "Hola", "voice": "es_ES-davefx-medium"}, "Primero descargá esa voz."),
    ({"text": "Hola", "voice": VOICE, "speed": 3}, "La velocidad debe estar entre 0,5 y 2."),
    ({"text": "Hola", "voice": VOICE, "speed": "rápido"}, "La velocidad debe estar entre 0,5 y 2."),
])
def test_generate_validates_its_input(client, fake_piper, body, msg):
    install_voice()
    r = client.post("/api/tts", json=body)
    assert r.status_code == 400 and r.get_json()["error"] == msg
    assert fake_piper == []


def test_a_voice_with_an_empty_model_or_broken_config_is_not_installed(client, fake_piper):
    install_voice()
    (tts.VOICES / f"{VOICE}.onnx.json").write_text("{trunc")
    assert client.get("/api/tts/voices").get_json()["voices"][0]["installed"] is False
    install_voice()
    (tts.VOICES / f"{VOICE}.onnx").write_bytes(b"")
    assert client.get("/api/tts/voices").get_json()["voices"][0]["installed"] is False
