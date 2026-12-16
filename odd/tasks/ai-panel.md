# AI panel redesign and catchy title ideas
Objective: make the IA tab modern, organised and professional, and replace the "Ideas de gancho" generator (which only copies transcript sentences) with real catchy title ideas. Runs locally with no download.
Branch: `feat/ai-panel` (from `feat/pro-editing`). Local only, no push. Runners: pytest, `node --test backend/tests/js`, E2E `backend/tests/e2e/browser_flow.py`.

## Specs
- S1 — IA tab layout. The tab is `pAI()` in library.js. Organise it into clear cards/sections with consistent spacing, matching the Audio/Subtítulos/Medios redesigns (sub-tabs or section cards, short button labels that never wrap, no squashed or disabled-looking controls without explanation):
  - "Buscar momentos": video select, count, duration range and the main button. The transcription status is shown as a small badge.
  - "Resultados": the result list, or a friendly empty state.
  - "Exportar en lote": output format, layout and subtitle style, plus "Exportar seleccionados (n)". The section is disabled with an explanation while nothing is selected. "Eliminar estilo" appears only when a custom style is selected.
  - "Herramientas del clip": a tidy grid of tool buttons with icons — Subtítulos automáticos, Quitar silencios, Quitar tomas repetidas, Auto-ritmo, Voz en off, Mi estilo, Reencuadre (seguir a quien habla / persona fija) and Ideas de título. The tools that need a selected clip are disabled with a title explaining why when no clip is selected.
  - Everything that worked keeps working.
- S2 — Catchy title ideas. User: "estas ideas de ganchos, eso no meda ideas buenas todas son malas … me da ideas de lo que el video dice pero no me da idea un titulo por si mismo en general del video titulos que enganchen ninguno engancha tiene que ser buenos que llamen la atencion".
  - Replace `ai.hook_options` (backend/app/ai.py) with a local title generator. It extracts the video's topic and hooks from the asset/video name and the transcript of the whole video, or of the selected range when one is given:
    - main subject noun phrase(s) and named things;
    - numbers and money amounts (e.g. "$1", "$10.000"), and comparisons ("X vs Y");
    - superlatives and emotional words;
    - questions, first-person actions (abrí, gasté, compré, probé…).
  - It fills a library of at least 40 Spanish title formulas grouped by type: Curiosidad, Reto/Experimento, Dinero, Comparación, Advertencia, Pregunta, Lista/Top, Reacción/Emoción.
  - Example shapes for a video named "Mistery Box de Cartas Pokémon $1 vs $10.000":
    - "Abrí una Mystery Box de $10.000 de cartas Pokémon y esto salió"
    - "$1 vs $10.000: ¿vale la pena la caja cara?"
    - "Nadie esperaba lo que salió en esta caja de $10.000"
    - "No compres una Mystery Box Pokémon sin ver esto"
  - Rules:
    - Titles are grammatical: no dangling fragments, no doubled punctuation, sentence case, proper ¿¡ pairs.
    - Titles are 30–70 characters, with at most one emoji (optional).
    - Every title mentions the topic.
    - Titles never just copy a transcript sentence.
    - Titles are deduplicated.
    - Titles are scored: specificity (numbers/money/named topic), curiosity gap, length sweet spot 40–60.
    - Return the best 12, covering at least 4 types.
  - Deterministic for the same input, but "Más ideas" asks for another batch (a `seed`/`page` param) that doesn't repeat the previous titles.
  - Works without a transcript too, using the name only.
- S3 — Title ideas dialog. The dialog `openHooks` (dialogs.js) is renamed in the UI to "Ideas de título". It shows:
  - the ideas grouped by type, with chips;
  - for each idea, "Copiar" and "Agregar como texto" (same behaviour as today's Agregar);
  - "Más ideas";
  - a short line showing the detected topic (e.g. "Tema detectado: Mystery Box de cartas Pokémon").
  The endpoint stays `GET /api/assets/<aid>/hooks` (start/end optional) with a new response shape `{topic, ideas:[{text,type,score}], ...}`. Keep `options` as a list of strings for compatibility.
- S4 — Non-regression: existing E2E AI-tab steps stay green (update selectors as needed); the AI suggestions request count step stays at one fetch.

## Tasks
- T1 — S1 — delegated writer A — done. E2E 5 new steps. Short tool labels with full aria-labels; tools not tied to a clip stay enabled.
- T2 — S2, S3 — delegated writer B — done. pytest RED (module missing) → 50 pass. titles.py has 80 formulas in 8 types. Risk: item 3, the /hooks response shape (only consumer openHooks, rewritten; `options` kept).
Trigger: two independent units with disjoint surfaces, launched together. The parent runs one seam check (full suites) at the end.

## Log
L1 (2026-12-15) — user request, verbatim: "[Image #1] vamos a mejorar esta parte mas moderno mas organizado que se vea profecional [Image #2] estas ideas de ganchos, eso no meda ideas buenas todas son malas [Image #3] me da ideas de lo que el video dice pero no me da idea un titulo por si mismo en general del video titulos que enganchen ninguno engancha tiene que ser buenos que llamen la atencion ? continua".
- Image 1: the IA tab (video select, 5 clips, 20–60 s, Buscar mejores clips, Resultados, batch export controls, tool buttons).
- Image 3: the hooks dialog with "Empecé a 10, si hombre", "500", "Empecé a 10, si hombre. 500… ¿te lo esperabas?" and "Lo que nadie te cuenta: empecé a 10, si hombre. 500".
L2 — Cause: `ai.hook_options` takes the first two transcript sentences and appends two fixed tails. Decision: a local template + keyword engine, with no download. A local LLM would give better titles but needs a ~1 GB model; offer it to the user later as an option.
L3 (2026-12-15) — Both units delivered. Seam check: pytest 577, Node 210, E2E 114/114. Sample titles for the Mystery Box video: "Nadie esperaba lo que salió en la Mystery Box de $10.000", "No gastes $10.000 en la Mystery Box hasta ver esto", "Mystery Box de cartas Pokémon: $1 vs $10.000, ¿cuál gana?". Lista/Pregunta titles are more generic. Item 3 was the requested change and its only consumer is updated, so no verifier.
