# Avisos de terceros / Third-party notices

ClipForge Studio is distributed with the open-source components below. Each keeps its own license.
Full license texts are in each project's repository and inside the installed `_internal` folder.

## Bundled in the Windows installer

| Component | License |
| --- | --- |
| Python runtime | PSF License 2.0 |
| Flask, Werkzeug, Jinja2, MarkupSafe, ItsDangerous, Click, Blinker | BSD-3-Clause |
| Waitress | Zope Public License 2.1 |
| NumPy | BSD-3-Clause (plus 0BSD, MIT, Zlib, CC0 for bundled parts) |
| OpenCV (opencv-python-headless) | Apache-2.0 (its wheel also carries LGPL-2.1 FFmpeg-based video I/O libraries from OpenCV) |
| YuNet face detector model (`face_detection_yunet_2023mar.onnx`, OpenCV Zoo, Shiqi Yu) | MIT |
| VitTrack tracker model (`object_tracking_vittrack_2023sep.onnx`, OpenCV Zoo) | Apache-2.0 |
| Noto Emoji colour images (`backend/app/static/emoji/*.png`, googlefonts/noto-emoji) | Apache-2.0 |
| faster-whisper | MIT |
| CTranslate2 | MIT |
| ONNX Runtime | MIT |
| Hugging Face Hub, Tokenizers | Apache-2.0 |
| SentencePiece | Apache-2.0 |
| yt-dlp | Unlicense (public domain) |
| Argos Translate | MIT |
| Anthropic Python SDK (`anthropic`), OpenTelemetry API | Apache-2.0 |
| httpx2, httpcore2, idna | BSD-3-Clause |
| Pydantic, pydantic-core, annotated-types, typing-inspection, AnyIO, jiter, h11, truststore, docstring-parser | MIT |
| sniffio | MIT OR Apache-2.0 |
| typing-extensions | PSF License 2.0 |
| pywebview | BSD-3-Clause |
| SoundCard (system audio for screen recording) | BSD-3-Clause |
| cffi, pycparser | MIT / BSD-3-Clause |
| pythonnet, clr-loader | MIT |
| PyInstaller bootloader | GPL-2.0-or-later with the PyInstaller exception, which permits distributing the built application under any license |
| certifi | MPL-2.0 |
| tqdm | MPL-2.0 and MIT |
| Requests, urllib3 | Apache-2.0 / MIT |
| PyYAML | MIT |
| Microsoft Edge WebView2 Evergreen bootstrapper | Microsoft redistributable license terms |

## Not bundled

- **FFmpeg** is licensed under the GPL (the build used here is GPLv3). It is NOT included: the installer uses the copy
  already on the PC or installs `Gyan.FFmpeg` through WinGet. ClipForge Studio runs `ffmpeg` and `ffprobe` as separate programs.
- **PyAV** is NOT included. Its wheel bundles GPL FFmpeg libraries (x264/x265). Audio for transcription is decoded
  by the system FFmpeg; a minimal stand-in module (`app/av_stub`) only satisfies faster-whisper's `import av`.
- **Stanza** (needs PyTorch) and **MiniSBD** (AGPL-3.0) are NOT included. Argos Translate imports them only to split
  sentences; a stand-in (`app/argos_compat.py`) satisfies those imports and splits caption phrases on punctuation.
- **Piper** (GPL-3.0) voices and engine are optional, downloaded on demand and run as a separate process.
- **AI models** (Whisper, translation packages) are downloaded when first used and keep their own licenses.
- **Content packs** are downloaded on demand from the `packs-1` GitHub release and are not part of the installer:
  OpenMoji 17.0.0 stickers and symbols (CC BY-SA 4.0, attribution "OpenMoji"), and the fonts Anton, Bebas Neue,
  Bangers, Pacifico, Poppins and Montserrat (SIL OFL 1.1) and Permanent Marker and Luckiest Guy (Apache 2.0). Each
  pack carries its licence text.
- **Overlay effects** (`packs-2` and `packs-3` releases) are generated procedurally with FFmpeg by this project, are not part of
  the installer, and are released under CC0 1.0 (no attribution required, shown as "ClipForge"); each pack carries `LICENSE.txt`.
- **GIPHY** content is searched with the user's own API key and is subject to GIPHY's terms ("Powered by GIPHY").

## Installer tooling

The setup is built with Inno Setup (Inno Setup License) and the app with PyInstaller.
