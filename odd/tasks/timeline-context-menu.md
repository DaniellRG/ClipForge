# ClipForge Studio — right-click menu on the timeline
Objective: a context menu on timeline clips (and on empty lane space) with the editing actions the user showed, wired to existing store/actions helpers where they exist. Branch: `feat/timeline-context-menu` from `fb7fba3` (local only). Runners: pytest, `node --test backend/tests/js`, E2E `backend/tests/e2e/browser_flow.py`.

## Specs
### S1 — Clip context menu
User (L1): “en la linea de tiempo falta colocarle que salgan mas funciones como sale aquí en esta captura que uno de ejemplo yo le doy clic derecho a la linea de tiempo y sale todo esas opciones si me entiendes falta eso.” Screenshot items (in order): “Copiar Ctrl+C”, “Duplicar Ctrl+D”, “Pegar Ctrl+V”, “Dividir en el cabezal Ctrl+B”, “Cortar a la izquierda del cabezal Q”, “Cortar a la derecha del cabezal W”, “Fusionar clips seleccionados”, “Congelar fotograma F”, “Mejorar”, “Ajustar al cuadro”, “Rellenar cuadro”, “Separar audio”, “Guardar audio como…”, “Generar subtítulos”, “Conservar solo la voz”, “Quitar la voz”, “Silenciar M”, “Bloquear pista”, “Eliminar”.
Acceptance: right-clicking a clip selects it and opens a menu at the pointer (keyboard: Shift+F10 / ContextMenu key on the selected clip; Esc closes; arrow keys move; items disabled with reason when not applicable, e.g. playhead outside the clip, locked track, no audio). Each edit is one undo step and reuses existing store helpers (`splitClip`, `duplicateClip`, `removeClip`, `freeStart`, `placeAssetClip`, `ensureTrack`, `change`). Items:
- Copiar / Pegar / Duplicar: in-app clipboard; Pegar places a copy at the playhead on the clip's track (free slot), works for every clip type.
- Dividir en el cabezal (also Ctrl+B; existing S key kept).
- Cortar a la izquierda / derecha del cabezal (Q / W): trim the part before/after the playhead, keeping media in-point, speed and volume keys consistent.
- Unir con el siguiente (stands for “Fusionar clips seleccionados”; the editor has single selection): enabled only when the next clip on the track continues the same media (same asset/type/speed, adjacent within one frame, contiguous in-point); merges into one clip.
- Congelar fotograma (F): video clips; inserts a 2 s still of the frame at the playhead (server extracts the frame as a PNG asset) and pushes the rest of that clip — and later clips on the same track — 2 s to the right.
- Ajustar al cuadro / Rellenar cuadro: set `fit` (existing field).
- Separar audio: video with audio → adds an audio clip of the same asset/range/speed on an audio track, mutes the video clip's own audio; one undo step.
- Guardar audio como…: downloads the clip's audio range (with speed) as an audio file (server job, same-origin guarded, no path from the client).
- Generar subtítulos: existing auto-captions for the clip.
- Silenciar (M): toggles the clip's `mute`. Bloquear pista: toggles the track's `locked`. Eliminar (Delete): existing removal.
- Also listed for convenience: existing creator actions for video clips (Quitar silencios, Quitar tomas repetidas, Auto-ritmo…).
### S2 — Lane menu (empty space)
Right-click on empty lane space: Pegar (at the clicked time), Agregar texto aquí (text tracks), Silenciar pista, Bloquear/desbloquear pista.
### S3 — Deferred items (need a decision)
“Mejorar”, “Conservar solo la voz”, “Quitar la voz”: real voice/music separation needs an AI model (e.g. Demucs, a large PyTorch download) — not implemented until the user decides; not shown in the menu meanwhile.

## Tasks
- T1 — S1–S2 — delegated writer (trigger: long-session context backstop) — done (`9da58d8` media endpoints, `651de75` menu). RED: pytest 25 fail / Node ERR_MODULE_NOT_FOUND → GREEN: pytest 292, Node 98, E2E 46/46. Risk: none (new routes behind the same-origin guard; `volumeAt` moved to clipops.js and re-exported unchanged).
- T2 — S3 — deferred by the user (L2): not now.

## Log
### L1 — 2026-12-14 user request (verbatim)
“2. en la linea de tiempo falta colocarle que salgan mas funciones como sale aquí en esta captura que uno de ejemplo yo le doy clic derecho a la linea de tiempo y sale todo esas opciones si me entiendes falta eso.” (screenshot of another editor's clip context menu with the items quoted in S1).

### L2 — 2026-12-14 user decision on S3
Question: whether to add voice/music separation (Demucs, ~1–2 GB) after the menu. User: “lo demas si lo colocas pero lo que pesa 2 gb todavia eso no lo colcas”. S1–S2 go ahead; S3 (“Mejorar”, “Conservar solo la voz”, “Quitar la voz”) stays out for now.

### L3 — writer delivery
Clip menu with all S1 items plus Quitar silencios / tomas repetidas / Auto-ritmo; lane menu (Pegar here, Agregar texto aquí, Silenciar/Bloquear pista); disabled items show the reason; Shift+F10; shortcuts Ctrl+C/V/B, Q, W, F, M via the same command table. Freeze frame: `POST /api/assets/<aid>/frame` (PNG asset), 2 s still inserted, rest shifted, one undo step. Save audio: job `POST /api/assets/<aid>/audio-range` → m4a in `TEMP/audio-ranges`, `GET /api/audio-ranges/<token>/download`, pruned after 1 h; speeds > 0 are clamped to 0.25–4. Menu does not close on scroll (focus scrolled `#tl-scroll`). Not covered by E2E: Guardar audio (backend tests only), Ctrl+C/V/B, enabled join path (pure tests only), lane menu. Pre-existing bug noted: `need_asset()` crashes on unknown ids (new routes use their own 404 lookup).

