# Professional subtitles panel
Objective: reorganise the Subtítulos tab (library left column) into sub-tabs with a visual style picker, one-click position/size, script-to-subtitles and SRT import.
Branch: `feat/pro-subtitles` (from `feat/desktop-and-projects`). Delivery: local only, no push. Runners: `cd backend && ../.venv/Scripts/python.exe -m pytest -q`, `node --test backend/tests/js`, E2E `CLIPFORGE_E2E_PORT=<port> .venv/Scripts/python.exe backend/tests/e2e/browser_flow.py <tmpdir>`.

## Specs
UI strings in neutral Spanish (the existing UI uses voseo in some hints; keep consistency with surrounding strings). Code, comments and tests in English.
- S1 — Sub-tabs: the Subtítulos tab gets sub-tabs like the inspector's Audio tab (`.subtabs`): "Automáticos", "Guion" and "Estilo".
  - "Automáticos" holds the subtitle language select, the "Subtítulos automáticos" button, a "Solo el clip seleccionado" toggle (on: only the selected video clip; off: every video with voice; disabled with an explanatory title when no video clip is selected), Exportar .SRT, Importar .SRT, Borrar todos, and the existing transcript list.
  - "Guion" holds S4.
  - "Estilo" holds S2 and S3, with the existing fine controls (font, colours, sliders, toggles, save-style button) under a collapsible "Más opciones" (closed by default).
  - The selected sub-tab persists while the panel re-renders.
- S2 — Visual style picker: a dropdown-like control replaces the row of preset chips. The closed control shows the current preset's name plus a live sample ("Aa" in its font, colours, outline, box). Opening it lists every caption preset (`S.presets.caption`, plus saved styles already merged there) each rendered as a sample. It is keyboard accessible (button with `aria-haspopup="listbox"`, list `role="listbox"`, options `role="option"`, arrows/Enter/Esc), and choosing one applies it exactly as the old chips did (keep size, `word:true`, `keywords:true`, one undo step).
- S3 — One-click position and size:
  - Segmented "Posición" Abajo / Centro / Arriba sets `y` of every caption clip and stores `p.captionStyle.pos` ('bottom'|'middle'|'top') so new captions use it. y values: vertical aspect bottom .74, horizontal bottom .85, middle .5, top .18.
  - Segmented "Tamaño" Pequeño / Mediano / Grande sets `p.captionStyle.size`: vertical .035/.045/.06, horizontal .045/.06/.075.
  - Each is one undo step. The active segment reflects the current values (Mediano/Abajo for defaults). A size not matching any preset shows none active.
  - autoCaptions, script and SRT import use the stored position instead of the hard-coded .74/.85.
- S4 — Script ("Guion"): a textarea ("Escribí o pegá el texto que querés mostrar en pantalla…") and an "Agregar subtítulos" button. Text is split into phrases: line breaks and sentence punctuation (. ! ? …) end a phrase, and long phrases are cut at word boundaries to at most 42 characters (vertical) / 60 (horizontal). Each phrase becomes one caption clip lasting its reading time: clamp(chars / 15 s⁻¹, 1.2 s, 6 s). Words get evenly distributed timings within the clip so the karaoke highlight works. Phrases are placed one after another starting at the playhead on the "Subtítulos" text track (ensureTrack); if any would overlap an existing clip on that track, a new text track is used instead. One undo step; empty text → toast, nothing changes. Hint under the button: "Un subtítulo por frase, con el tiempo que lleva leerlo, uno detrás de otro desde el cabezal."
- S5 — Importar .SRT: file picker (.srt, .vtt). Parse SRT and WebVTT (CRLF/LF, BOM, optional cue numbers/identifiers, `,` or `.` milliseconds, multi-line text joined with a space, strip tags like `<i>`/`{\an8}`, ignore malformed cues). Each cue becomes a caption clip at its own times on the "Subtítulos" track, with even word timings. Existing captions that overlap the imported range are replaced. One undo step; toast with the count; a file with no valid cues → error toast, nothing changes.
- S6 — Non-regression: existing caption rendering/export unchanged for projects without `captionStyle.pos` (snapshot tests stay green); Exportar .SRT keeps its output; the old chips behaviour (keep size) is preserved by the picker.

## Tasks
- T1 — S1–S6 — delegated writer (trigger: long-session context backstop) — pending. Risk: none expected (UI + optional style field); confirm against the diff.

## Log
L1 (2026-12-15) — user request, verbatim: "[Image #1] sera que mejoramos el apartado de los subtitulos que se vea mas profecional como aqui tu que [Image #2] dices" (image 1: current Subtítulos panel; image 2: another editor with sub-tabs Subtítulos / Subtítulos automáticos, "Transcribir la voz de este clip" toggle, Guion textarea, style dropdown "Comic" with sample, Posición Abajo/Centro/Arriba, Tamaño Pequeño/Mediano/Grande, "Añadir subtítulos", Importar SRT…/Exportar SRT…, hint "Un título por frase, manteniendo el tiempo que lleve leerlo, uno tras otro en el primer carril con hueco.").
L2 — Proposal sent (5 points: sub-tabs, visual style picker, position/size one click, Guion, Importar .SRT; no new downloads). User: "ok dale". Decision: three sub-tabs (Automáticos, Guion, Estilo) so the script has its own place.
