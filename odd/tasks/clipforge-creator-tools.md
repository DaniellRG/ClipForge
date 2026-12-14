# ClipForge Studio — creator tools (retakes, "Mi estilo", 15 s preview)
Objective: add the free, local creator features chosen after reviewing six TikTok "edit with Claude" videos. Branch `feat/creator-tools` (from `fix/clipforge-audit-fixes` @ d2d690a). Delivery: local work-unit commits, no push (no remote configured). Runners: `cd backend && ../.venv/Scripts/python.exe -m pytest -q`; `node --test backend/tests/js` (repo root); E2E `.venv/Scripts/python.exe backend/tests/e2e/browser_flow.py <shotdir>`.

## Specs

### S1 — Remove repeated takes ("quitar tomas repetidas")
From the review table (L2): “Quitar **tomas repetidas** | ❌ No | ✅ Fácil: se detectan frases duplicadas en la transcripción”. Agreed plan (L3): analyse the transcript by phrase, detect repeated or near-identical phrases (“hola soy… hola, soy Daniel”) and keep the **last take** of each phrase; same dialog pattern as “Quitar silencios” (each discarded take with its text, a checkbox, listen button, ruler mark), applied in one Ctrl+Z; offers to transcribe first if the video has no transcript.
Acceptance:
- Pure, unit-tested detection over transcript segments `[{start_ms, end_ms, text}]`: text normalised (case, accents, punctuation); a segment is a discarded take when a later segment within 30 s starts with the same words (≥ 60 % of its words as a common prefix, minimum 2 words) or shares ≥ 70 % of its words (Jaccard); the cut covers the discarded segment up to the start of the next segment; only the part inside the clip counts (reuses the silence mapping for speed and clip bounds).
- Dialog lists every detected take, all checked by default; unchecking excludes it; apply removes the checked ones in one undo step; marks on the ruler while open.
- Assumption: detection works on Whisper segments; a false start merged inside one segment is not detected (word-level detection is a possible follow-up).

### S2 — "Mi estilo" (saved style presets)
From the review table (L2): “"Mi estilo" guardado (subtítulos, colores, ritmo) | 🟡 Parcial: hay estilos de subtítulos | ✅ Fácil: presets de estilo completos”. Agreed plan (L3): save the whole look as a named preset — caption style, text font/colours/animation, silence and take parameters, format (9:16, 16:9…); apply with one click to a new or the current project; export/import as a file; reuse the existing caption styles without duplicating.
Acceptance: details fixed when T2 starts (explore caption-style application first); backend storage validated (name ≤ 60 chars, data ≤ 64 KB JSON object); apply is one undo step; export/import as `.json` with strict validation.

### S3 — 15-second preview before exporting
From the review table (L2): “Vista previa de 15 s antes de exportar | ❌ No | ✅ Fácil”. Agreed plan (L3): in *Exportar*, a “Vista previa (15 s)” button renders quickly at 480p only the stretch from the playhead and shows it in the dialog; background job (cancellable, listed in *Trabajos*); the temporary file is deleted when the dialog closes.
Acceptance: details fixed when T3 starts (explore the export pipeline first); the preview never appears in the exports list; start and length validated server-side.

### S4 — Future, not in this feature: selling the product
User (L3): web page + installable app with subscription, free tier, “eso es mas adelante”. Only constraint now: new features are written so they can later be gated per plan (one entry point per tool). No licensing/auth work in this feature.

## Tasks
- T1 — S1 — inline — verified: `tests/js/retakes.test.mjs` (6 tests, RED module missing → GREEN); E2E step "repeated takes are listed with the kept phrase and only the checked ones are cut in one undo step" (26/26, transcript fixture written to the E2E SQLite); 94 pytest, 39 Node. Risk: none (no backend change; reuses `silenceCuts`, `cutRange`, marks event).
- T2 — S2 — inline — pending.
- T3 — S3 — inline — pending.
- T4 — S1–S3 — close: full suites, README, plan, memory; independent verifier only if a task's Risk line names a high-risk item.

## Log
### L1 — 2026-12-14 user (original request)
“mira estos videos … mira todo estos videos dime si es posible de colocarle todo esto a mi Editor de video pero que sea gratis que se pueda hacer que no se tenga que pagar nada … dime si es posible hacer todo esto agregarle a mi editor de videos”

### L2 — Review of the six videos
Downloaded and transcribed locally (yt-dlp + faster-whisper small on CPU). All six use Claude Code (paid plan); features shown: silence and repeated-take removal, auto subtitles, saved personal style, frame/15 s previews, animated text with easing (GSAP), transitions, SFX per animation, pacing rules, TTS voice, Remotion/HyperFrames motion graphics, one-line script-to-reel, AI-generated animation styles. Review table given to the user; recommendation: start with retakes, “Mi estilo”, 15 s preview. Hardware: RTX 5060 8 GB, 28 GB RAM.

### L3 — 2026-12-14 user
“ok ok en tonces dale, pero estaba pensando hacer este proyecto tanto como pagina por que quiero vernder este proyecto … eso es mas adelante cuando se aya terminado de hacer y todo el proyecto este funcionando” → feasibility answered (desktop app with licence first, merchant-of-record payments, FFmpeg/yt-dlp/Remotion licensing notes). Then: “realiza un plan detallado de todo lo que vas hacer y después trabajas”. Plan = this document; starting T1.

### L4 — T1 repeated takes
Detection is client-side over `GET /api/assets/<id>/transcript` segments (`static/js/retakes.js`, reusing `silenceCuts` for clip/speed mapping), so no backend change. Entry points: inspector, IA panel, palette — one function `removeRetakes`, so it can be gated per plan later (S4). Ruler mark title made generic ("Tramo a quitar").
