# ClipForge Studio — clips from Twitch and Kick VODs
Objective: extend “Clips desde enlace” (YouTube only) to Twitch and Kick recorded broadcasts (VODs), with an in-app preview to mark ranges, manual and AI clips. Branch: `feat/stream-vod-clips` from `a08fd2e` (local only, user chose no remote). Delivery: local commits. Runners: pytest (`cd backend && ../.venv/Scripts/python.exe -m pytest -q`), `node --test backend/tests/js`, E2E `backend/tests/e2e/browser_flow.py`.

## Specs
### S1 — Twitch and Kick links in “Clips desde enlace”
User (L1): “quiero tambien sacar clic de twitch y kick como se hace en yotube … poder coger tambien el link de arriba colocarlo en mi programa y que me cargue la previa vista y asi sacar los clic de twitch como tambien de kick para poder aporvechar al maximo este boton de clic desde enlace, aprovechar ese boton para sacar clic de diferentes lugares”.
Acceptance: the same dialog accepts YouTube, Twitch VOD (`https://www.twitch.tv/videos/<digits>`, also `m.twitch.tv`, `twitch.tv`) and Kick VOD (`https://kick.com/<channel>/videos/<uuid>`) links; anything else is rejected with a clear message (strict allow-list + canonical URL, never a raw URL to yt-dlp). Titles, labels, errors and the dialog name the detected platform instead of “YouTube”. YouTube behaviour is unchanged.

### S2 — Preview and marking for Twitch/Kick
“que me cargue la previa vista”: the dialog plays the VOD (lowest HLS quality) inside the app and “Marcar inicio/fin” reads its current time, like YouTube. Measured 2026-12-14: Twitch/Kick VODs are HLS (`m3u8_native`, 160p–1080p60); Kick playlists send `Access-Control-Allow-Origin: *`, Twitch CDN sends none, so the browser cannot fetch Twitch directly → the local server proxies the preview playlist and its segments behind an opaque token (only the host/base path resolved by yt-dlp for that VOD; no client-supplied URLs; size/time limits; tokens expire). Edge has no native HLS → vendored `hls.js` (Apache-2.0) under `static/vendor/`.

### S3 — Clips from the marked ranges and AI suggestions
Manual ranges download only those ranges (yt-dlp `download_ranges`, as YouTube). AI suggestions work too; assumption: Kick has no audio-only stream, so AI fetches the lowest-quality stream of the whole VOD (Twitch uses `Audio_Only`); the dialog warns that AI on long broadcasts downloads the whole audio/lowest quality first.

## Tasks
- T1 — S1–S3 — delegated writer (trigger: long-session context backstop; one unit, backend + frontend depend on each other) — pending.

## Log
### L1 — 2026-12-14 user request (verbatim)
“faltan varias cosas 1. quiero colocar una cosa [Image #1] quiero tambien sacar clic de twitch y kick como se hace en yotube [Image #2] tu sabes que hay videos ya grabados de los creadores de poder coger tambien el link de arriba colocarlo en mi programa y que me cargue la previa vista y asi sacar los clic de twitch como tambien de kick para poder aporvechar al maximo este boton [Image #3] de clic desde enlace, aprovechar ese boton para sacar clic de diferentes lugares”. Images: the Medios panel, a Kick channel's “Emisiones recientes / Todos los videos”, and the “Clips desde enlace” button.

### L2 — mapping
Explorer map: dialog `dialogs.js:279-545` (`youtubeVideoId`, `youtubePlayerApi`, `loadPreview`, ranges, `createManualClips`, `analyzeVideo`); routes `main.py:451-532`; `ingest.py` `normalize_youtube_url` (allow-list), `_yt_opts`, `yt_download_audio_temp` (`ba`), `yt_download_ranges` (+batch); tests fake yt-dlp with `_FakeYDL` in `tests/test_residuals.py:90-136`; no CSP. Pre-existing weakness noted: `/api/youtube/info` and `/api/assets/import-youtube` pass unvalidated URLs to yt-dlp (out of scope unless touched).
