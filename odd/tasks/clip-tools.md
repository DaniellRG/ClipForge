# Clip tools pack (stage A → 1.0.22)
Objective: auto zoom on strong moments, emojis in captions, one-click voice cleanup, automatic facecam for streamer layouts, thumbnail maker; plus job labels for track/listen.
Branch: feat/clip-tools · Delivery: ask-on-risk · Runners: `pytest` (backend/tests), `node --test backend/tests/js`, e2e `backend/tests/e2e/browser_flow.py`.

## Specs
- **S0 Job names.** The Trabajos panel shows «Seguir a un sujeto» and «Escuchar el clip» for the `track` and `listen` jobs instead of their internal names.
- **S1 Auto zoom.** User picked idea 1: "Zoom automático en los momentos fuertes. Detectar gritos, risas o picos de audio y hacer un zoom-in corto, como en los Shorts virales." Peaks of the clip's audio (FFmpeg, no download) give short zooms (fast in, smooth out); intensity suave/medio/fuerte; preview and export match; one undo step; existing camera tools (follow subject / speaker) keep working.
- **S2 Emojis in captions.** Idea 2: "Emojis y palabras resaltadas en los subtítulos." Keyword highlight already exists; add a Spanish word→emoji list (no download) and an «Emojis» switch in the caption style, at most one emoji per phrase; preview and export match on Windows and Linux.
- **S3 Voice cleanup in one click.** Idea 4: "Limpieza de voz en un clic." A «Limpiar voz» action applies the existing Reducir ruido + Mejorar voz + Normalizar to the selected clip (or all clips with voice) in one undo step.
- **S4 Automatic facecam.** Idea 5: "Plantillas para streamers. Un clic para el formato vertical con facecam arriba y juego abajo, detectando dónde está la facecam." The streamer layout finds the facecam box (a still corner rectangle with a face) with the bundled face detector; when none is found it asks to mark it as today.
- **S5 Thumbnail maker.** Idea 3: "Generador de miniaturas. Elegir el mejor cuadro del clip (cara expresiva, nitidez) y armar una miniatura con el título elegido encima." Best 3 frames (sharp, face, expression/motion), pick one, add title (can come from Ideas de título), colour/style, export PNG 1280×720 or 1080×1920.
- **Already present (not rebuilt):** autosave + crash-recovery draft (`store.js`), per-clip denoise/voice/normalize (`audiofx.js`), keyword highlight in captions (`subs_ass.py`), stack/two-panel layouts with manual facecam crop (`actions.js`).
- Constraints: no GPL/AGPL in the Windows installer; no network at run time; tests never touch real user data or the network; Spanish UI strings, English code/comments.

## Tasks
- [x] T0 — S0: job labels. Route: inline. RED (track, listen unnamed) → GREEN; node 377.
- [x] T1 — S1: auto zoom. Route: inline. `peaks.strong_moments` + `POST /api/assets/<id>/strong-moments`, `autozoom.js` → `kf.scale` keys (existing keyframes, so preview/export already match). RED → GREEN: 9 pytest, 4 node; e2e 166/166.
- [x] T2 — S2: caption emojis. Route: inline. Commit: (this commit) feat(captions): add colour emojis over captions. GREEN: test_caption_emojis 22 passed, emojis.test.mjs 2, e2e 169/169, pytest 1194, node 383.
- [x] T3 — S3: one-click voice cleanup. Route: inline. Commit: feat(audio): clean the voice in one click. GREEN: audiofx.test 13, e2e 174/174, pytest 1195, node 385.
- [ ] T4 — S4: automatic facecam. Route: inline.
- [ ] T5 — S5: thumbnail maker. Route: inline.

## Log
- L1 (2026-12-29, user, verbatim): "me interesa del 1 al 5 y el 7" (from the ideas list) and later "antes de arrancar, realiza un plan detallado de cada cosa de cada paso que vas a realizar para que todo quede bien ordenado y todo funcionando".
- L2 — Plan shown (stage A = this doc; B assistant; C agent mode; D MCP server). Found already present: autosave/recovery, per-clip voice fx, keyword highlight, manual facecam layouts. User: "si dale arranca".
- L3 — T1: 10 min of audio scanned in 0.36 s (20/20 bursts found). Zoom uses the clip's scale keyframes, so the existing preview/export path renders it; existing camera keys (follow subject/speaker) untouched.
- L4 (2026-12-29): T2 done. Colour Noto 2D PNGs (Apache-2.0, row in THIRD-PARTY-NOTICES) overlaid above the caption in the export, `<img>` in the preview. Found while checking: the emoji was anchored to the caption centre and covered the first line of a two-line caption; now the export estimates libass lines (measured: line = 1.0 fs, glyph 0.42-0.52 fs) and the preview anchors to the drawn text top. Also found a pre-existing mismatch, out of scope: the preview uses CSS font-size = fs (em) while libass `\fs` is ascent+descent, so preview captions/texts look ~1.1x (Arial) to ~1.4x (Arial Black) bigger than in the export. Next: T3.
- L5 (2026-12-29): user: "si dale, arreglalo ahora y después seguí con T3". Preview text size fixed to match libass: CSS size = fs / (ascent+descent ratio measured with canvas), line-height = fs, weight 700 (at 800 Windows draws "Arial" as Arial Black), width max-content capped at 88% (an absolute box at left 50% only got half the stage, so it wrapped early). e2e: Arial Black 0.464 fs/char vs libass 0.461; Arial 0.523 vs 0.52. Also fixed a Windows race in media cache publish (os.replace denied while another request reads the published waveform). Checks: pytest 1195, node 383, e2e 171/171.
- L6 (2026-12-29): T3 done. «Limpiar voz» (AI tab tool + button in the clip's Audio → Tratamientos) sets denoise + voice + normalize in one change(): the selected clip with sound, else every unmuted video with sound; music/audio clips only when selected; locked tracks skipped. Next: T4.
