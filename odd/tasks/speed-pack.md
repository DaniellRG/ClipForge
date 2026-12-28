# Feature: Speed pack (export and AI)
Objective: make the slowest export and AI paths faster, based on the 2026-12-28 benchmark (face reframe took 42 s for 60 s of video; x264 export 13.2 s vs NVENC 5.9 s; Whisper used about 25% of the CPU).
Branch: `perf/speed-pack` · Delivery: `ask-on-risk` · Runner: `cd backend && ../.venv/Scripts/python -m pytest -q`, `node --test tests/js/`.

## Specs
- S1 — Face reframe reads the video sequentially instead of seeking twice per sample. It must give the same samples (t and t+0.12 s at 4 Hz).
- S2 — Export uses the working hardware encoder by default when the user never chose otherwise. The user's explicit choice is kept.
- S3 — "AI clips from a link" (the batch section download) downloads at most 1080p, falling back to the best available when no ≤1080p stream exists. Manual section clips keep the best quality, because the user may export 4K.
- S4 — Analyzing the same link again with the same language and model reuses the cached transcript, title, duration and heatmap. It skips the audio download and the transcription.
- S5 — Whisper keeps the loaded model in memory between jobs and releases it after 5 minutes idle. The thread count stays at the CTranslate2 default (see L3).
- User request (verbatim): "si dale, arranca con el paquete de velocidad" (package = items 1–5 of the 2026-12-28 report).

## Tasks
- [x] T1 S1 inline — faces.py sequential read (RED: 81 seeks; GREEN 2 tests; real 60 s 1080p: 44.5 s → 3.5 s)
- [x] T2 S2 inline — dialogs.js hardware default (RED: no export; GREEN node 368; also fixes the saved choice being reset by the first drawCodecs)
- [x] T3 S3 inline — ingest.py 1080p cap (RED 3 failed; GREEN 96 stream/link tests)
- [x] T4 S4 inline — link analysis cache (RED import error; GREEN 6 tests; related suites 144 passed; cache saving is best effort)
- [x] T5 S5 inline — Whisper model cache (RED 3 failed/4 errors; GREEN 7 tests)

Route: all inline. Each unit is about 100 lines or less, so no writer trigger applies.

## Log
- L1 (2026-12-28) user: "bueno vamos a optimizar a mejorar organiza agilizar todo para que el programa se vea bien se cienta rapido no consuma tanto recursos etc" → chose "Exportar e IA", plus a review and research. The report was delivered, then: "si dale, arranca con el paquete de velocidad".
- L2 — CUDA Whisper is out of scope: CTranslate2 needs cuBLAS/cuDNN DLLs (a large download), and the bundle doesn't ship them. Only CPU threads and the model cache are in scope.
- L3 — Real Whisper "base" on 80 s of TTS speech (Ryzen 5700G, 16 threads), transcribe only: 4 threads 22.1–22.8 s, 6 threads 21.8 s, 8 threads 24.0–32.4 s, 16 threads 29.7 s. More threads are slower, so the thread change was dropped. The model load (0.6–1.2 s for base, more for small) is what the cache saves.
- L4 — Review (resilience + reliability) found 2 blockers: variable-frame-rate drift in faces.py, and the height-only cap degrading vertical 1080x1920 videos. Fixed in 447fc70 (frame timestamps; yt-dlp `format_sort res:1080`). Approved and acknowledged. 7 non-blocking advisories (R3-003..005, R4-002..005) are follow-ups. Full suite: 1105 pytest, 368 node.
- L5 (2026-12-28) user: "si dale, publica la 1.0.16 y pasala a main".
