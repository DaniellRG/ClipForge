# ClipForge Studio — professional audio panel and level meter
Objective: redesign the inspector's Audio tab like the user's reference (volume in dB, fades with curves, treatments, audio effects, beat marks) and add a stereo level meter next to the timeline. Branch: `feat/pro-audio` from `4115b39` (local only). Runners: pytest, `node --test backend/tests/js`, E2E `backend/tests/e2e/browser_flow.py`.

## Specs
### S1 — Audio tab, “Básico”
User (L1): “vamos a mejorar este apartado de audio por algo asi que se vea profesional como la imagen 2”. Reference sections: “Nivel de volumen” in dB with slider (−∞ … +20 dB, marks −24 −12 −6 0 +6 +12 +20) and numeric field, keyframe prev/add/next buttons (reuse the existing `volKeys` automation; “Agregar punto en el cursor” behaviour kept); “Fundido de entrada / Fundido de salida” numeric seconds with a small curve preview over the clip's waveform; “Cambiar el tono con la velocidad” toggle (off = pitch preserved, current behaviour; on = pitch follows speed, like tape) applied in export and preview; “Silenciar este clip”, “Bajar durante la voz” (existing) kept. Volume stays stored as the existing linear `vol` (0–2 today; dB is a view: 0 dB = 1.0, +6 dB ≈ 2.0; extend the max to +20 dB = 10.0 only if the renderer clamps safely — otherwise keep +6 dB and say so).
### S2 — “Tratamientos” (export + 15 s preview, server-side FFmpeg)
“Normalizar sonoridad” (loudnorm to about −14 LUFS), “Reducir ruido” (FFmpeg `afftdn`/`anlmdn`), “Mejorar voz” (gentle high-pass + presence EQ + compressor). Per-clip booleans, validated server-side, applied in `timeline_render` audio chain; a project without them renders byte-identical FFmpeg arguments (snapshot test). The tab says they are heard in the export and the 15 s preview (not in live playback) unless live WebAudio can approximate them honestly.
### S3 — “Efectos de audio” sub-tab
A small preset list applied with FFmpeg: Ninguno, Eco, Reverberación, Teléfono, Radio, Voz grave, Voz aguda, Robot (choose well-defined FFmpeg filter chains; one effect per clip, with an intensity 0–100 % where it makes sense). Same validation/snapshot rules as S2.
### S4 — “Ritmo” (beats)
“Encuentra los pulsos de la canción, los marca en su clip y hace que los cortes se ajusten a ellos.” Server job detects beats of an audio/video asset locally (FFmpeg decode to mono PCM + numpy onset/tempo; no new dependency, no network); beat marks are drawn on the clip in the timeline and the timeline snapping includes them when the clip's “Ritmo” toggle is on.
### S5 — Level meter next to the timeline
Reference image 3: a vertical stereo meter (L/R, dB scale 0 … −60, green/yellow/red, peak hold) at the right edge of the timeline area that moves while the preview plays (WebAudio AnalyserNode on the editor's playback graph); quiet when stopped; can be hidden.
### Out of scope
“Aislar la voz” needs a large AI model (user deferred ~2 GB downloads, see timeline-context-menu L2): not shown.

## Tasks
- T1 — S1–S3, S5 — delegated writer (trigger: long-session context backstop) — implemented (`47caa8c`). RED: 13 graph tests fail on the old renderer → GREEN (snapshot of the no-audio-fields graph taken first, unchanged). Risk: item 3 (editor playback routed through a GainNode) → independent verifier running.
- T3 — S1, S4, S5 — verifier fixes — inline — implemented (see L3)
- T2 — S4 — implemented (`8373c01`): click tracks 90/120/150 BPM detected; tone/noise rejected (confidence 0.12). Totals: pytest 337, Node 114, E2E 55/55 (4 runs, no flake).

## Log
### L1 — 2026-12-14 user request (verbatim)
“vamos a mejorar este apartado de audio [Image #1] por algo asi que se vea profesional [Image #2] como la imagen 2 me gustara mejorar hay en la linea de tiempo colocar esa barra de sonido [Image #3] como lo ves hay en la imagen 3”. Image 1: current Audio tab (Volumen %, Agregar punto en el cursor, Silenciar este clip, hint, Quitar silencios, Quitar tomas repetidas). Image 2: reference panel with tabs Video/Audio, sub-tabs Básico / Efectos de audio, “Nivel de volumen” 0 dB slider −∞…+20 with keyframe arrows, fade-in/out curves with seconds fields, “Aislar la voz”, “Cambiar el tono con la velocidad”, “Tratamientos”: Normalizar sonoridad, Reducir ruido, Mejorar voz, “Ritmo”. Image 3: timeline with a stereo L/R level meter on the right (0 to −60).

### L2 — writer delivery
Deviations: volume capped at +6 dB (export clamps keyframes at 2.0 and the timeline volume line stops at 2.0), marks −24/−12/−6/0/+6; editor playback now goes above 0 dB through a GainNode and `preservesPitch` follows the pitch toggle; fade curve is a plain curve (not over the waveform); “Ritmo” sits under “Efectos de audio”; beat analysis reads the first 30 min. No observed RED for the pure Node modules (written before their tests). Pre-existing inconsistency found: the renderer multiplies `vol` by volume keyframes while the editor treats keyframes as absolute levels (preview ≠ export when both are used) — not changed. Screenshot reviewed by the parent (Audio tab Básico + meter moving).


L3 (2026-12-15) — Independent verifier: S2, S3 PASS; S4, S5 PARTIAL; S1 FAIL. Fixes (T3):
- B1 blocker: preview wrote `tap.gain.value` (a GainNode has no `.value`), so >0 dB was silent in the editor. Now `setTapGain` sets `gain.gain.value`. New E2E assertion "live gain at vol 2 = 2": RED with the old line (54/55, gain=1), GREEN with the fix.
- Steady FFmpeg tones (110–3000 Hz, 15/60 s) gave false beats: normalisation inflated the 16-bit ripple. `detect` now requires a raw 99th-percentile onset flux ≥ 5 (tone ~0.3, clicks ~1000; clicks at -30 dB still 120 BPM). Test: 6 FFmpeg tones, RED 5 fail → GREEN.
- Audio nodes are disconnected when a clip leaves the stage (`untapMedia`). Wrapped elements keep receiving gain even while the context is suspended. A suspended context resumes on pointer or key gestures.
- Beat cache is cleared after relinking an asset.
- The −14 LUFS promise: no UI text promises it (the note only says where it is heard). No change.
- Not covered: the pre-gesture case (browser autoplay policy) has no automated check. The meter design falls back to the plain element volume until the first gesture.
Totals: pytest 343, Node 114, E2E 55/55.
