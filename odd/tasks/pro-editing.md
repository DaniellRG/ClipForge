# Pro editing tools (8 light features inspired by Concat)
Objective: add eight editing features that need no new downloads (FFmpeg only): keyframes, clip animations, reverse, flip, speed ramps, blend modes, stabilize, HEVC/AV1 + 4K60 export.
Branch: `feat/pro-editing` (from `fix/clip-link-dialog`). Delivery: local only, no push; one work-unit commit per writer unit. Runners: `cd backend && ../.venv/Scripts/python.exe -m pytest -q`, `node --test backend/tests/js`, E2E `CLIPFORGE_E2E_PORT=<port> .venv/Scripts/python.exe backend/tests/e2e/browser_flow.py <tmpdir>`.
Reference: ideas from https://github.com/jub0t/Concat (AGPL-3.0) — ideas only, no code copied.

## Specs
General rules for every S#:
- Preview and export must match. What the editor shows is what FFmpeg renders, within a small tolerance.
- Projects without the new fields render byte-identical FFmpeg graphs. The snapshot tests in `backend/tests/snapshots` stay green.
- Every edit is one undo step.
- UI strings are in Spanish, consistent with the app; code, comments and tests in English.
- New fields are optional and validated server-side. Bad values are rejected or ignored and never crash the render.
- FFmpeg arguments come only from validated enums or numbers.

- S1 — Keyframes for position, scale, rotation and opacity. Today only volume has points.
  - Video, image and text clips can have keyframes for x, y, scale, rotation and opacity.
  - Inspector: next to each of those controls there is a diamond button. It adds or removes a key at the playhead, and there are "previous/next key" arrows.
  - Changing a value while the playhead is on a key updates that key. Changing it while the clip has keys but the playhead is not on one adds a key.
  - Easing per key: Lineal, Suave (ease in-out), Entrada, Salida.
  - Keys are drawn as small diamonds on the clip in the timeline.
  - Preview interpolates per frame. Export reproduces the same motion.
- S2 — Clip animations "Entrada", "Salida" and "Bucle" for video, image and text clips.
  - Entrada: Ninguna, Fundido, Zoom de entrada, Zoom de salida, Deslizar desde izquierda/derecha/arriba/abajo, Pop.
  - Salida: the mirrored set.
  - Bucle: Ninguno, Pulso, Sacudida, Balanceo, Flotar.
  - Each has a duration, and Bucle has a speed.
  - They combine with S1 keys and with the existing fades.
- S3 — Reverse ("Reproducir al revés"), in the inspector and the clip context menu.
  - It runs as a background job that creates a reversed copy of the clip's used range. The copy is a new generated media in the project, audio reversed too.
  - The clip then points at it, keeping its timeline position, duration and speed. One undo step restores the original.
  - The job processes long ranges in chunks so memory stays bounded.
  - Reversing again returns to the original media rather than reversing twice.
- S4 — Flip: "Voltear horizontal" and "Voltear vertical" toggles for video and image clips (inspector and context menu). Preview and export match.
- S5 — Speed ramps (curved speed) for video clips, in the inspector's Velocidad tab.
  - Presets: Ninguna, Montaje, Héroe, Bala, Salto, Flash entrada, Flash salida.
  - "Personalizada" is an editable curve with 2–6 points between 0.1× and 10×.
  - The clip's timeline duration follows the curve's integral; the source range stays the same. The timeline and the preview update live.
  - Export may approximate the curve with constant-speed segments of at most 0.1 s of output each, video and audio included. Audio pitch follows the existing pitch toggle.
- S6 — Blend modes for video, image and text clips over the layers below: Normal, Pantalla, Multiplicar, Superponer, Aclarar, Oscurecer, Diferencia, Suma.
  - Preview uses CSS `mix-blend-mode`. Export uses FFmpeg `blend` on the composited base.
  - Normal keeps the current overlay path unchanged.
- S7 — Stabilize ("Estabilizar"), in the inspector and the context menu.
  - It runs as a background job that creates a stabilized copy of the used range, as a new generated media. The clip points at it, keeping its timing.
  - It uses vidstab (vidstabdetect + vidstabtransform) when available, otherwise deshake.
  - Strength levels: Suave, Normal, Fuerte. Progress is shown and the job can be cancelled.
  - One undo step restores the original.
- S8 — Export formats.
  - Códec: H.264 (default, current behaviour unchanged), HEVC (H.265) and AV1.
  - Resolución: up to 2160p (4K). Frame rate: up to 60 fps.
  - Optional "Usar la placa de video" toggle. It is shown only when a hardware encoder for the chosen codec works on this PC, checked once with a tiny test encode and cached; otherwise the software encoder is used. Software encoders: libx265 and libsvtav1, or libaom-av1 when svt is missing.
  - The export dialog explains size and compatibility in one line per codec.
  - The 15 s preview keeps H.264.
  - Encoders missing from the user's FFmpeg are hidden.

## Tasks
- T1 — S4, S6, S8 — delegated writer W1 (trigger: long-session context backstop; units run sequentially because they share timeline_render.py, preview.js and inspector.js) — done. RED 15 fail (flip/blend) and 10 fail (export wiring) → GREEN. Real FFmpeg check: flip mirrored, screen blend in gbrp. Risk: none (see L3).
- T2 — S1, S2 — delegated writer W2 — done. Node RED (modules missing) → 20 pass; Python 13 fail → 37 pass; ASS text 6 fail → 16 pass; shared vectors checked in Node and Python. Real FFmpeg: centroid .2→.8, fade-in darker first frame. Risk: none (split/trim of clips without `kf` unchanged; snapshots byte-identical).
- T3 — S3, S5, S7 — delegated writer W3 — done, verified (L6). Node RED (module missing) → 23 pass; mediapanel 1 fail → 12 pass; Python ramp 16 fail → 18 pass; test_derive has no observed RED. Real FFmpeg: reverse across chunks, stabilize motion 42.9→20.1 (vidstab) / 23.0 (deshake), Bala duration within one frame. Risk: item 2 (new routes passing subprocess args) and item 4 (jobs, temp dirs, cancellation).

## Log
L1 (2026-12-15) — The parent compared Concat's README feature list with the editor and proposed 8 light features: "Animación por puntos clave de posición, escala, rotación y opacidad", "Animaciones de entrada, salida y bucle para clips", "Reproducir al revés", "Voltear horizontal y vertical", "Rampas de velocidad", "Modos de fusión", "Estabilizar un video tembloroso", "Exportar en HEVC o AV1, más livianos, y en 4K a 60 fps". User: "dale, agrega las 8 funciones livianas".
L2 — FFmpeg 9.1 (gyan full build) on this PC has libx265, libsvtav1, libaom-av1, the nvenc/qsv/amf encoders for HEVC and AV1, vidstabdetect/vidstabtransform, deshake, reverse/areverse, hflip/vflip and blend. Another PC's FFmpeg may lack some of them, so features detect them at runtime. Design choices:
- Reverse and stabilize create derived media through jobs. The `reverse` filter buffers whole clips in RAM, and the preview can then play the derived file natively.
- Speed ramps export as short constant-speed segments.
L3 (2026-12-15) — W1 delivery. Deviations:
- Blend applies to video and image only. Text is drawn by ASS after the overlays.
- The flip goes right before rotation, matching the CSS order.
- The flip menu items live in ctxmenu.js.
- Export now rejects an unknown resolution, fps outside 1–60, or an invalid codec/hardware value with 400.
Parent check on that stricter validation (named item 3): the old dialog only offered 480–2160 and 24/30/60, and a project's fps is limited to 24/30/60 (inspector select and default 30). No value the app sends is rejected, so it is not an unrequested break and no verifier is needed.
On this PC, h264_nvenc passes the test encode. Totals: pytest 407, Node 161, E2E 89/89.
L4 (2026-12-15) — W2 delivery. Opacity is exported by stepping `colorchannelmixer@mo` per output frame with `sendcmd`. x/y/scale/rotation use pruned `t` expressions. Deviations:
- The motion keys live in `c.kf`, because `c.keys` is already used by the AI reframe crop keys.
- A property without keys edits its static value.
- Scale keys are ignored at export when the clip starts with a Barrido/Zoom transition (README says so).
- Text with keys or an animation ignores its own entrance preset.
- Split/cut rebuild an eased segment from 6 linear pieces and drop the entrance/exit at the cut.
- Clips with keys can't be joined.
- One "Suavizado" select sets every key under the playhead.
Parent review: inspector screenshot OK (diamonds, prev/next, Suavizado, timeline diamonds). Totals: pytest 466, Node 186, E2E 98/98.
L5 (2026-12-15) — W3 delivery. Deviations:
- `c.ramp` stores `span` too, and the maths uses a closed form plus bisection.
- Video export uses one `setpts` time map; audio is real segments.
- The segment cap is relaxed to total/400 for long ramps.
- Trimming turns a preset ramp into custom points.
- `derivedFrom` carries `span` and `prev`.
- Reverse works on audio too.
- The reverse chunk length shrinks for big frames.
- The Python ramp maths lives in timeline_render.py.
Not tested: cancellation mid-reverse, and ramps beyond the 400-segment cap.
Parent: re-ran E2E after the writer's last cosmetic edit (109/109) and Node (210). The ramp screenshot shows the Héroe curve, but the ramped clip shows no thumbnails in the timeline — handed to the verifier.
L6 (2026-12-15) — Independent verifier (items 2 and 4). No BLOCKER.
- Security: every route is behind the origin guard; bad numbers, enums and bools are rejected with 400/404; every value in a filter string is validated.
- Concurrency: cancelling at several points leaves no assets, files or processes behind; same-asset jobs are serialised by the job lock.
- Differential: `build_command` on 8 representative projects is byte-identical between b96e5e3 and HEAD.
- Ramped and reversed clips do keep their thumbnails; the blank strip in the screenshot was the new sprite still loading.
- Verdicts: S3, S7 and S8 PASS. S1, S2, S4, S5 and S6 PARTIAL: tests pass, but the verifier did not run its own real-FFmpeg spot checks or a PUT round-trip. The writers' real-FFmpeg checks are recorded in L3–L5.
- SHOULD-FIX fixed: deleting a "processed" asset left its file in IMPORTS. `_remove_owned_media` now covers 'processed' (pytest RED → GREEN). Also added a startup sweep of TEMP/derive left by a killed job (`derive.cleanup_work`; RED → GREEN).
- Notes left as they are:
  - Sprite positions use the average speed on ramped clips.
  - Reversing a ramped clip keeps the same curve.
  - Parallel /api/encoders can run the test encode twice.
  - A dict `quality` still fails in the job, as before the feature.
- Totals: pytest 527, Node 210, E2E 109/109.
