# PyInstaller onedir build. FFmpeg, WebView2 Runtime, and AI models are not bundled.
from PyInstaller.utils.hooks import collect_all, collect_data_files
from pathlib import Path

root = Path(SPECPATH)
datas = [
    (str(root / "backend" / "app" / "static"), "app/static"),
    (str(root / "backend" / "app" / "models"), "app/models"),
    (str(root / "packaging" / "assets" / "clipforge.ico"), "packaging/assets"),
    (str(root / "THIRD-PARTY-NOTICES.md"), "."),
]
binaries = []
hiddenimports = ["app.desktop", "app.main", "app.updates", "app.version", "app.av_stub", "app.argos_compat", "app.recorder", "app.recorder_win", "waitress", "webview", "webview.platforms.edgechromium"]
for package in (
    "flask", "waitress", "numpy", "cv2", "faster_whisper", "ctranslate2",
    "yt_dlp", "argostranslate", "webview", "clr_loader", "pythonnet", "anthropic",
):
    package_datas, package_binaries, package_hiddenimports = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_hiddenimports

# System audio capture of the screen recorder: soundcard reads its C header (.h) at import time.
datas += collect_data_files("soundcard")
hiddenimports += ["soundcard", "soundcard.mediafoundation", "_cffi_backend"]

a = Analysis(
    [str(root / "backend" / "desktop_entry.py")],
    pathex=[str(root / "backend")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # PyAV's wheel bundles GPL FFmpeg libraries (x264/x265): it is never shipped. app.av_stub stands in for the
# `import av` inside faster-whisper; audio is decoded by the system FFmpeg (see app/ai.py decode_audio).
# Argos Translate imports Stanza (needs PyTorch) and MiniSBD (AGPL-3.0) at import time; neither ships.
    # app.argos_compat stands in for both imports and splits caption phrases on punctuation instead.
    excludes=["av", "stanza", "minisbd", "piper_tts", "torch", "torchaudio", "tensorflow"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [], exclude_binaries=True, name="ClipForgeStudio",
    debug=False, bootloader_ignore_signals=False, strip=False, upx=True,
    console=False, disable_windowed_traceback=False,
    icon=str(root / "packaging" / "assets" / "clipforge.ico"),
)
coll = COLLECT(
    exe, a.binaries, a.datas, strip=False, upx=True,
    upx_exclude=[], name="ClipForgeStudio",
)
