# ClipForge Studio — creator tools (retakes, "Mi estilo", 15 s preview)
Objective: add the free, local creator features chosen after reviewing six TikTok "edit with Claude" videos. Branch `feat/creator-tools` (from `fix/clipforge-audit-fixes` @ d2d690a). Delivery: local work-unit commits, no push (no remote configured). Runners: `cd backend && ../.venv/Scripts/python.exe -m pytest -q`; `node --test backend/tests/js` (repo root); E2E `.venv/Scripts/python.exe backend/tests/e2e/browser_flow.py <shotdir>`.

## Specs

### S1 — Remove repeated takes ("quitar tomas repetidas")
From the review table (L2): “Quitar **tomas repetidas** | ❌ No | ✅ Fácil: se detectan frases duplicadas en la transcripción”. Agreed plan (L3): analyse the transcript by phrase, detect repeated or near-identical phrases (“hola soy… hola, soy Daniel”) and keep the **last take** of each phrase; same dialog pattern as “Quitar silencios” (each discarded take with its text, a checkbox, listen button, ruler mark), applied in one Ctrl+Z; offers to transcribe first if the video has no transcript.
Acceptance:
- Pure, unit-tested detection over transcript segments `[{start_ms, end_ms, text}]`: text normalised (case, accents, punctuation); a segment is a discarded take when a later segment within 30 s starts with the same words (the whole earlier phrase of ≥ 2 words, or a common prefix of ≥ 3 words covering ≥ 60 % of it — changed in L6: a 2-word opening like “vamos a…” caused false positives) or shares ≥ 70 % of its words (Jaccard); the cut covers the discarded segment up to the start of the next segment, never short of its own end nor into the kept take; only the part inside the clip counts (reuses the silence mapping for speed and clip bounds).
- Dialog lists every detected take, all checked by default; unchecking excludes it; apply removes the checked ones in one undo step; marks on the ruler while open.
- Assumption: detection works on Whisper segments; a false start merged inside one segment is not detected (word-level detection is a possible follow-up).

### S2 — "Mi estilo" (saved style presets)
From the review table (L2): “"Mi estilo" guardado (subtítulos, colores, ritmo) | 🟡 Parcial: hay estilos de subtítulos | ✅ Fácil: presets de estilo completos”. Agreed plan (L3): save the whole look as a named preset — caption style, text font/colours/animation, silence and take parameters, format (9:16, 16:9…); apply with one click to a new or the current project; export/import as a file; reuse the existing caption styles without duplicating.
Acceptance (fixed at T2 start): `styles` table + `GET/POST/DELETE /api/styles` (upsert by name, 201 with id; 404 on unknown delete); data keys only `aspect` (one of the app formats), `captionStyle` (same validation as caption styles, shared helper), `text` (look keys only, hex colours, anim none/pop/fade, numbers clamped), `silence` (noise -90..0, min 0.1..10, pad 0..0.5); name 1–60 chars; JSON ≤ 64 KB; Spanish errors. Capture = format + caption style + look of the selected text (else first text, else saved default) + last silence values; apply = one undo step, restyles every text clip keeping content and size, sets the text default and silence defaults; `.clipforge-style.json` files with strict format check, imported through the same server validation.

### S3 — 15-second preview before exporting
From the review table (L2): “Vista previa de 15 s antes de exportar | ❌ No | ✅ Fácil”. Agreed plan (L3): in *Exportar*, a “Vista previa (15 s)” button renders quickly at 480p only the stretch from the playhead and shows it in the dialog; background job (cancellable, listed in *Trabajos*); the temporary file is deleted when the dialog closes.
Acceptance (fixed at T3 start): `POST /api/projects/<id>/preview {data, start, seconds=15}` → `preview` job rendering the same graph as the export at 480p/`ligera`, trimmed on the output (`-ss/-t`, so captions and overlays stay in sync), window clipped at the timeline end; start finite ≥ 0 and before the end, seconds 1–30, empty timeline rejected (Spanish errors, no job); file in `TEMP/previews/<uuid hex>.mp4`, served by `GET /api/previews/<token>/stream`, removed by `DELETE` (a file still open is left to the 1-hour prune); tokens must be 32 lowercase hex; never written to the exports table.

### S4 — Future, not in this feature: selling the product
User (L3): web page + installable app with subscription, free tier, “eso es mas adelante”. Only constraint now: new features are written so they can later be gated per plan (one entry point per tool). No licensing/auth work in this feature.

### S5 — Animated texts with easing
From the review table (L2): “Textos animados letra por letra, rebotes, curvas (GSAP) | 🟡 Solo pop y aparecer | ✅ Medio: más animaciones con curvas en el render”. User (L7): “si dale” to “¿Sigo con esas, empezando por textos animados y transiciones?”.
Acceptance:
- New entrance animations for text clips, besides the existing `none`, `pop`, `fade`: `bounce` (scale up with overshoot and settle), `slide` (rises into place), `zoom` (scales down from large), `blur` (unblurs while fading in), `typewriter` (letter by letter). Motion is eased (ease-out / overshoot), never linear.
- Export (ASS via libass, `backend/app/subs_ass.py`) and editor preview (`static/js/preview.js` `updateText`) use the same timings: entrance ≤ 0.4 s except `typewriter`, which reveals one character every ~0.05 s capped so the whole text appears within 1.5 s or half the clip, whichever is shorter.
- The inspector animation select lists all of them with Spanish labels; the server text-style validation for “Mi estilo” accepts them.
- Tests: pure animation math in Node (values at given times), ASS override tags per animation in pytest, one E2E check.

### S6 — Transitions between clips
From the review table (L2): “Transiciones | ❌ No | ✅ Medio: FFmpeg `xfade`”. User (L7) as in S5.
Acceptance:
- A video/image clip can have an incoming transition when it starts where the previous clip on the same track ends (within one frame): `fade` (cross-dissolve), `black` (dip to black), `slide` (pushes in from the right), `wipe` (left-to-right reveal), `zoom` (zooms in while dissolving). Duration 0.2–2 s, default 0.5 s, never more than half of either clip.
- Export performs a true overlap: the outgoing clip keeps showing during the transition (using more source media when available, otherwise holding its last frame); timeline duration and audio stay unchanged.
- Editor preview shows the transition; the inspector offers it on the incoming clip, plus “Aplicar a todos los cortes” for the clip's track; one undo step per action; invalid types/durations are rejected or clamped by the renderer.
- Tests: pure transition math in Node, FFmpeg filter-graph assertions in pytest, a real-render E2E check of a frame in the middle of a transition.

### S7 — Sound effects on animations
From the review table (L2): “Efecto de sonido en cada animación | ❌ No | ✅ Medio: biblioteca de sonidos libres (CC0)”. Fixed at T7 start: a built-in library of five effects (whoosh, pop, click, swoosh, ding) synthesized locally with FFmpeg on first use (no download, no licence), registered once as an audio asset (`source_type='sfx'`) and reused; recreated if deleted. A text with an animation or a video/image clip with an entrance transition shows “Efecto de sonido” in the inspector with a suggestion (pop for texts, click for typewriter, whoosh for transitions); “Agregar sonido” places it on the audio track “Efectos” at the clip start as one undo step. Unknown effect → 404 “Ese efecto no existe.”

### S8 — Auto-pacing
From the review table (L2): “Reglas de ritmo: cortes o zoom cada X segundos, gancho al inicio | ❌ No | ✅ Medio: "auto-ritmo" con zoom tipo punch-in”. Fixed at T8 start: “Auto-ritmo” on a selected video/image clip (inspector, IA panel, palette) cuts it every N s (1–10, default 3) and alternates a punch-in zoom (5–50 %, default 15 %, multiplying the clip's own scale). “Gancho al inicio” (default on) makes the first segment at most 1.5 s and zoomed. A tail shorter than half the interval stays on the last segment; total duration unchanged; cuts marked on the ruler before applying; values remembered in settings; one undo step.

### S9 — Local voice-over (TTS)
From the review table (L2): “Voz en off generada (TTS) | ❌ No | ✅ Medio: Piper o Kokoro en local, con voces en español”. User approved Piper (L-T9: “ok dale”). Fixed at T9 start: Piper (`piper-tts==1.9.1`, GPL-3.0) is optional (`requirements-tts.txt`) and only run as a separate process with the venv's Python, never imported. Catalog: es_AR-daniela-high, es_ES-davefx-medium, es_MX-claude-high, downloaded on demand into `STORAGE/voices` by a job. “Voz en off” (IA panel, palette) takes text (≤ 5000 chars, prefilled from a selected text clip), voice and speed (0.5–2), generates a WAV asset (`source_type='tts'`) and places it on the audio track “Voz en off” at the playhead as one undo step. Without Piper the dialog explains how to install it.

## Tasks
- T1 — S1 — inline — verified: `tests/js/retakes.test.mjs` (6 tests, RED module missing → GREEN); E2E step "repeated takes are listed with the kept phrase and only the checked ones are cut in one undo step" (26/26, transcript fixture written to the E2E SQLite); 94 pytest, 39 Node. Risk: none (no backend change; reuses `silenceCuts`, `cutRange`, marks event).
- T2 — S2 — inline — verified: `test_styles.py` (16 tests, RED no table → GREEN; caption-style endpoint regression kept), `tests/js/mystyle.test.mjs` (5, RED module missing → GREEN); E2E step "a saved style restores format and text look in one undo step" (27/27 twice); 110 pytest, 45 Node. Risk: item 3 (caption-style validation extracted into the shared `_clean_caption_style`; covered by `test_caption_style_endpoint_keeps_its_validation`).
- T3 — S3 — inline — verified: `test_preview.py` (13 tests, RED → GREEN), E2E step "15 s preview renders from the playhead, stays out of the exports list and is deleted on close" (real FFmpeg render, 15.0 s; 28/28); 123 pytest, 45 Node. Risk: item 3 (shared `render_project` gained the optional output window; full export unchanged and covered by the E2E export step) + item 2 (new file-serving route, token allow-list) → feature-end independent verifier.
- T5 — S5 — delegated writer A (worktree; trigger: parallel independent unit + long-session context backstop) — done, `8e81804` (merged). RED: pytest 11 fail / Node ERR_MODULE_NOT_FOUND → GREEN: pytest 146, Node 53, E2E 29/29 (worktree). Known gap: typewriter preview shows the revealed prefix (centred text may shift) while export keeps layout via alpha; slide export is piecewise linear.
- T6 — S6 — delegated writer B (worktree; same trigger) — done, `d0db772` merged in `d9aa7f2`. Snapshot of the no-transition filter graph taken before the change (unchanged after); pytest RED 9 fail on the old renderer → GREEN; seam check on merged code: pytest 163, Node 60, E2E 31/31.
- T7 — S7 — inline (no writer reason: one unit, ~250 lines) — done. RED: pytest 9 fail, Node ERR_MODULE_NOT_FOUND → GREEN: pytest 172, Node 63, E2E 32/32.
- T8 — S8 — inline — done (hook fix after verifier). RED: Node ERR_MODULE_NOT_FOUND → GREEN: Node 69, pytest 172, E2E 33/33.
- T9 — S9 — inline — done. RED: pytest collection error (no `app.tts`) → GREEN: pytest 184, Node 69, E2E 34/34 with and without a pre-downloaded voice. Risk: item 5 (new dependency).
- T4 — S1–S3 — close — verified: feature-end independent verifier (no blocker; caption-style validation identical to baseline on 30 000 fuzzed bodies; normal export command unchanged); 2 should-fix + retake false positives + overlap + fps fixed with tests (L6); 134 pytest, 47 Node, 28/28 E2E; verifier scratch removed.

## Log
### L1 — 2026-12-14 user (original request)
“mira estos videos … mira todo estos videos dime si es posible de colocarle todo esto a mi Editor de video pero que sea gratis que se pueda hacer que no se tenga que pagar nada … dime si es posible hacer todo esto agregarle a mi editor de videos”

### L2 — Review of the six videos
Downloaded and transcribed locally (yt-dlp + faster-whisper small on CPU). All six use Claude Code (paid plan); features shown: silence and repeated-take removal, auto subtitles, saved personal style, frame/15 s previews, animated text with easing (GSAP), transitions, SFX per animation, pacing rules, TTS voice, Remotion/HyperFrames motion graphics, one-line script-to-reel, AI-generated animation styles. Review table given to the user; recommendation: start with retakes, “Mi estilo”, 15 s preview. Hardware: RTX 5060 8 GB, 28 GB RAM.

### L3 — 2026-12-14 user
“ok ok en tonces dale, pero estaba pensando hacer este proyecto tanto como pagina por que quiero vernder este proyecto … eso es mas adelante cuando se aya terminado de hacer y todo el proyecto este funcionando” → feasibility answered (desktop app with licence first, merchant-of-record payments, FFmpeg/yt-dlp/Remotion licensing notes). Then: “realiza un plan detallado de todo lo que vas hacer y después trabajas”. Plan = this document; starting T1.

### L4 — T1 repeated takes
Detection is client-side over `GET /api/assets/<id>/transcript` segments (`static/js/retakes.js`, reusing `silenceCuts` for clip/speed mapping), so no backend change. Entry points: inspector, IA panel, palette — one function `removeRetakes`, so it can be gated per plan later (S4). Ruler mark title made generic ("Tramo a quitar").

### L5 — T2 "Mi estilo" and a recovered-draft bug
Adding the E2E step made the old intermittent reload failure deterministic: drafts were compared with the server copy as JSON text, and the server sorts keys. Fixed separately (`bb72d9a`, logged as L66 in the audit document). Silence dialog now remembers the last values (`S.settings.silence`), which "Mi estilo" captures and restores; text presets show "Mi estilo" first when a text default exists.

### L6 — Feature-end verification
Independent verifier (sonnet) over d2d690a..546ec99: S2 PASS (differential fuzz of the caption-style validator vs baseline: 0 diffs), S3 PASS (path traversal blocked by the 32-hex token allow-list, partial files removed on failure/cancel, previews never in exports), draft fix PASS, S1 plausible issue. Fixed with RED→GREEN tests: `/api/styles` 500 on a non-string aspect; preview 500 on malformed clips (now “La línea de tiempo no es válida.”); preview fps validated 1–120 (0 no longer silently means "default"); previews also pruned when a preview is requested; retakes: a 2-word common opening no longer counts unless it is the whole earlier phrase, and overlapping segments no longer leave the tail of a discarded take. Accepted nits: NaN equals null in the draft compare (JSON has no NaN). Scratch removed: /tmp/tmp.bfI4JpG4t7, /tmp/tmp.xtXQ254dJH, /tmp/vd, /tmp/vprobe-*.

### L7 — 2026-12-14 user
After the creator-tools report (“¿Sigo con esas, empezando por textos animados y transiciones?”): “si dale”. Plan extended with S5–S9; T5 and T6 run as two parallel bounded writers in isolated worktrees from `99b1edd` (shared files `preview.js`, `inspector.js`, `browser_flow.py`, `README.md` are merged by the parent).

### L-T5T6 — 2026-12-14 merge of the parallel writers
Both worktree branches merged into `feat/creator-tools` (conflicts only in import lines of `preview.js` and adjacent E2E steps; kept both). Parent fix on merge: the typewriter preview kept only the revealed prefix, so centred text shifted while typing; unrevealed characters now stay in the layout as an invisible span (matches the export, which reveals with alpha). E2E asserts equal width partial vs full (195/195); its RED on the old preview was not run. Writer B also made `splitClip` drop `transIn` from the right half (a cut inside one clip must not clone the transition) and added `backend/tests/snapshots/` outside its declared surface (test-only snapshot; accepted). Known limits: black dip goes to the project background colour; transition preview rendering checked only for JS errors, export frames checked for a real blend. Risk: none — the no-transition render arguments are pinned by the snapshot test. Worktrees, branches and writer scratch removed.



### L-T7 — 2026-12-14 sound effects
`sfx.py` synthesizes with lavfi (`anoisesrc` + filters for whoosh/swoosh, `aevalsrc` for pop/click/ding) into IMPORTS and registers through `ingest.register_asset` under a lock (no duplicates on double click). Tests check each effect is a short, audible (peak > 3000) 48 kHz WAV asset. The new library asset exposed two E2E steps that assumed the first library asset is the video (`S.assets[0]`, `.card.first`); the transition step now picks a video asset and the SFX step deletes the asset it created. Risk: none.

### L-T8 — 2026-12-14 auto-pacing
Pure planner `pacing.js` (cuts + per-segment scales, options clamped); the dialog reuses `splitClip(id, t, true)` inside one `change()` and the silence ruler marks for the cut preview. One test expectation of mine was wrong (a 10 s clip with a cut at 19 s would leave a 1 s tail, which the rule merges) and was corrected to an 11 s clip before implementing. Risk: none.

### L-T9 — 2026-12-14 user approved Piper; voice-over delivered
Question: “¿Te parece bien que instale Piper (`pip install piper-tts` en el venv) y descargue una voz en español?” — user: “ok dale”. Installed `piper-tts 1.9.1` into `.venv` (wheel inspected first: GPL-3.0-or-later, deps onnxruntime + pathvalidate). Because the user plans to sell the product, Piper is kept optional and process-separated. Voices are downloaded by the user from the dialog (none placed in the real data dir by me). Real smoke test in scratch storage: download 8 s, synthesis 8 s (model load), 4.1 s of audible 22 kHz speech. pytest fakes Piper (no network/models); E2E generates real speech only when `CLIPFORGE_E2E_VOICES` points to downloaded voices.

### L-VERIFY2 — 2026-12-14 feature-end verifier (T5–T9) findings fixed
Independent verifier (sonnet, item 5): S5 S6 S7 PASS (≈244 renderer edge cases through real ffmpeg, all OK; no-transition graph byte-identical; pop/fade ASS unchanged), S8 PARTIAL, S9 PARTIAL. Fixed with tests (RED: pytest 4 fail, Node 1 fail → GREEN): `/api/tts` gave 500 on a non-string `voice` (blocker) → 400; `/api/sfx` no longer maps a KeyError inside registration to “Ese efecto no existe.”; a voice counts as installed only with a non-empty model and a valid JSON config (interrupted download); the hook cut now applies to short clips when ≥ 0.5 s remains after it (S8 “first segment at most 1.5 s”); blank line in `subs_ass.py`. Accepted notes: orphan `transIn` after duplicate/paste is ignored unless adjacent; string durations crash `project_duration` (pre-existing, unchanged since baseline). Verifier scratch `/tmp/tmp.8s6bnbN1Rs` and diff files removed. Final: pytest 188, Node 70, E2E 34/34.

### L-PREVIEW-AUTO — 2026-12-14 user feedback on S3
User (screenshot of the export dialog): “mira esto no me convece de precionar un boton para que me de una vista previa, prefiero que ya me salga la vista previa directamente que no tenga que precionar un boton”. S3 changed: the 15 s preview starts automatically when the export dialog opens, with an in-box progress placeholder sized to the project aspect; closing the dialog cancels a running preview job (or deletes a finished one). The button was removed. E2E updated (RED not run: the old dialog had the button and needed a click); the export step now waits for the export's own video instead of any dialog video. Node 70, E2E 34/34.

