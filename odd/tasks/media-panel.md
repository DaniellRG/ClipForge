# Professional Media panel
Objective: make the Medios tab (library left column) compact and professional: one Importar menu instead of five buttons, category filters with counts, sort, search and waveform thumbnails for audio.
Branch: `feat/media-panel` (from `feat/pro-subtitles`). Delivery: local only, no push. Runners: `cd backend && ../.venv/Scripts/python.exe -m pytest -q`, `node --test backend/tests/js`, E2E `CLIPFORGE_E2E_PORT=<port> .venv/Scripts/python.exe backend/tests/e2e/browser_flow.py <tmpdir>`.
Reference: the user's ideas come from https://github.com/jub0t/Concat (AGPL-3.0). Take ideas only; copy no code or assets.

## Specs
UI strings in Spanish consistent with the surrounding UI; code/comments/tests in English.
- S1 — One import control. The buttons Importar, YouTube, Clips desde enlace, Grabar, Lista de cortes and "Medios de otros proyectos (n)" are replaced by a single split button:
  - The main part, "Importar", opens the file picker exactly like today's Importar.
  - The arrow part opens a menu with: "Archivos del equipo…", "YouTube…", "Clips desde enlace (YouTube, Twitch, Kick)…", "Grabar…", "Lista de cortes…" and "Medios de otros proyectos (n)…".
  - The last item only appears when n > 0; it opens the existing picker (`.pick-asset`).
  - Each item runs the same function as the old button.
  - The menu is keyboard accessible: button `aria-haspopup="menu"`, `role="menu"`/`menuitem`, arrows, Enter, Esc returning focus. It closes on outside click.
- S2 — Category filters with counts, a compact row of chips, because the column is narrow: Todos · Video · Audio · Imágenes · Generados.
  - "Generados" are assets with source_type 'tts' or 'sfx'.
  - Each chip shows its count over the open project's media (`projectAssets()`). Categories with 0 items are hidden, except Todos.
  - The chosen filter persists in `S.settings.mediaFilter` and falls back to Todos when its category becomes empty.
  - A filter with no results shows a short hint.
- S3 — Sort and search:
  - An icon button opens a menu: "Más recientes" (default), "Más antiguos", "Nombre (A-Z)", "Duración". Persisted in `S.settings.mediaSort`.
  - A small search field filters cards by name (case and accent insensitive). It is shown when the project has more than 6 media.
- S4 — Audio cards show a waveform thumbnail drawn from `GET /api/assets/<id>/peaks`, instead of the wave icon. Use the bar style of the reference: green bars with warmer tops. If peaks fail, fall back to the icon. Peaks are fetched lazily and cached per asset id. Keep the duration badge and the TXT tag.
- S5 — Layout polish:
  - The header row holds the split button plus the sort button.
  - The chips sit under it, then the grid.
  - The empty-project drop zone stays.
  - Cards keep drag-and-drop, double click, the add button, Relocalizar for missing files, and the remove button.
- S6 — Non-regression: every import path still works and the existing E2E steps stay green. Steps that clicked the removed buttons go through the new menu.

## Tasks
- T1 — S1–S6 — delegated writer (trigger: long-session context backstop) — done. Node 11 new tests (RED: module missing → GREEN). E2E 7 new steps, old button steps routed through the menu. Risk: none (UI only; ctxmenu.js unchanged; peaks read-only).

## Log
L1 (2026-12-15) — user request, verbatim: "si quieres mejoramos esta parte de medios [Image #1] que se vea mas profecional o esten esos botones ocupando espacio buscar un acomodo que se vea bien mira como esta este [Image #2] mira de aqui donde estoy sacando las ideas https://github.com/jub0t/Concat". Image 1: current Medios panel (five buttons, one card, "Medios de otros proyectos (15)"). Image 2: reference panel with a left category list (Medios: Todos los…, Vídeo 2, Audio 1, Imágenes; Generado: Voz, Procesado), a dashed "Importar" button, a clock/sort dropdown and an audio card with a green/yellow waveform.
L2 — Decision: the library column is narrow (~360 px), so categories are chips instead of a left sub-list. Concat is AGPL-3.0; the README does not describe its media panel, so the design follows the screenshot.
L3 (2026-12-15) — Writer delivery. Deviations: icons live in util.js (chev/clock already there); "Generados" (tts/sfx) is exclusive, not also counted under Audio; the waveform canvas uses opacity 0 until drawn so the IntersectionObserver fires; no `aria-expanded` on the arrow because `openMenu` has no close hook. Parent review: screenshots of the import menu (6 items) and the Audio filter with waveform look clean. Totals: pytest 344, Node 153, E2E 75/75 (one full green run).
