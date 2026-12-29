# AI assistant, stage B (target 1.0.23)

Objective: a chat panel opened from a top icon that talks to the AI provider the user picks and knows the clips. Branch `feat/ai-assistant`. Delivery: ask-on-risk. Test runner: pytest (`backend/tests`), node --test (`backend/tests/js`), e2e `tests/e2e/browser_flow.py`.

## Specs

- **S1 Top icon and panel.** Plan: "**Ícono arriba** (al lado de «IA») que abre un panel de chat."
- **S2 Providers.** Plan: "**Proveedores:** Claude, GPT, Gemini, OpenRouter (Hermes y cientos más) y Ollama/LM Studio (local, gratis)." Verified against the official docs (L2): Claude through the official `anthropic` SDK (user's choice, L3); GPT, Gemini, OpenRouter, Ollama and LM Studio through the shared Chat Completions shape (`/chat/completions`, `Authorization: Bearer`, images as `image_url` base64 data URLs). Ollama `http://localhost:11434/v1`, LM Studio `http://localhost:1234/v1`, no key.
- **S3 Keys.** Plan: "Se guardan en el almacén seguro del sistema (Windows o Linux), nunca en el proyecto ni en los logs." and "Un botón «Probar conexión»."
- **S4 What the app sends.** Plan: "la transcripción del clip y algunos cuadros. Mandar algo a la nube pide tu OK la primera vez y queda avisado siempre; con Ollama no sale nada de tu PC."
- **S5 What it does.** Plan: "ideas, títulos, ganchos, qué cortar y qué clip conviene más. Muestra el gasto aproximado por consulta." Assumption: the cost is shown only where the price is known (Claude, from Anthropic's price table) and as "gratis" for local providers; elsewhere the tokens used are shown.
- **S6 Tests.** Plan: "Con un proveedor falso, sin red: cómo se arma el pedido, cómo se manejan los errores (clave inválida, sin saldo, sin conexión) y que la clave no aparezca en ninguna respuesta ni archivo." and "Una prueba real con tu clave, si querés, y solo cuando lo autorices."

- **S7 Local preview.** "si dale arregla todo y dejame probarlo antes de subirlo a github". Resolve the blocked LAN and long/empty chat turns, isolate conversations by provider, add a clear control and prepare local 1.0.23. No publishing.

## Tasks

- [ ] T6 — S2, S4, S6, S7. Inline, 74933d8. RED two LAN and two history cases; GREEN 17 API and 8 JS. Risk: item 2 (provider credential guard). Targeted validation blocked by Claude quota.
- [x] T7 — S1, S4, S6, S7. Inline. Separate chat context, clear the active conversation and prepare a local preview. Risk: item 2 (privacy), item 5 (local launcher). RED: stale endpoints accepted, local draft/history leaked in Edge, clear unavailable. GREEN: 19 API, 393 JS, 190 Edge steps. Commit: fix(assistant): isolate chats and prepare a local desktop preview.

- [x] T1 — S3: secure key store (Windows DPAPI via ctypes, Linux Secret Service via `secret-tool`, no plain text) + tests. Route: inline. Commit: feat(assistant): keep AI provider keys in the system secure store. GREEN: test_secret_store 10. Risk: item 2 (credentials).
- [x] T2 — S2, S5, S6: provider clients (Claude SDK, Chat Completions over urllib), error messages, cost, test connection + fake-provider tests. Route: inline. Commit: feat(assistant): talk to Claude, GPT, Gemini, OpenRouter and local models. GREEN: test_assistant 28. Risk: item 2 (keys only in headers, scrubbed from errors; cloud hosts fixed).
- [x] T3 — S3, S4, S5: endpoints (config, key, test, chat), clip context (transcript + frames), cloud consent enforced by the server + tests. Route: inline. Commit: feat(assistant): chat about the clips with consent before anything goes to the cloud. GREEN: test_assistant_api 15. Risk: item 2 (keys, consent guard).
- [x] T4 — S1, S4, S5: top icon, settings view, chat view, quick prompts, consent dialog, cost line + e2e. Route: inline. Commit: feat(assistant): add the chat panel next to IA. GREEN: node assistant 6 (391 total), e2e 184/184.
- [x] T5 — packaging (requirements, PyInstaller spec, notices), full suites. Route: inline. Commit: build(assistant): package the Anthropic SDK and recommend libsecret-tools. GREEN: pytest 1272, node 391, e2e 184/184. Risk: item 5 (dependencies, installer).

## Log

- L8 (2026-12-29) — "si dale arregla todo y dejame probarlo antes de subirlo a github". Baseline f25be27. Prior review requires a bounded correction. Estimate 180 changed lines. No remote delivery.
- L9 — Reviewed 74933d8 and preview. Independent verification found no blocking regressions. Fixed draft-only clearing and checked cancel in Edge. Backend: 1276 passed, one failure acquiring the desktop mutex held by the running installation. Confirmed the default lock is held and reran the Windows test successfully with an isolated mutex name in memory. No real cloud calls. Native validation of T6 remains pending after Claude reached its limit. Close the installed desktop app before using Probar ClipForge.bat. No publication.

- L1 (2026-12-29, user, verbatim): "si dale, arrancá con la etapa B del asistente IA"
- L2 — Docs checked: Gemini `https://generativelanguage.googleapis.com/v1beta/openai/` + Bearer; OpenRouter `https://openrouter.ai/api/v1/chat/completions` (+ optional `HTTP-Referer`, `X-OpenRouter-Title`; the first request with a new HTTP-Referer creates a public app, so none is sent); Ollama `http://localhost:11434/v1/` with vision via data URL; LM Studio `http://localhost:1234/v1` (`/v1/models`, `/v1/chat/completions`); OpenAI `image_url.url` accepts a base64 data URL. Anthropic: 401 authentication_error, 402 billing_error, 403 permission_error, 429 rate_limit_error, 529 overloaded_error.
- L3 (2026-12-29, user choice): "Librería oficial (Recomendado)" for Claude. Installed `anthropic` 2.25.0 (Apache-2.0; deps anyio, docstring-parser, httpx2, jiter, opentelemetry-api, pydantic, sniffio, truststore, typing-extensions).
- L4 — T2 done: `app/assistant.py`. Cloud providers ignore a custom base URL so the key never reaches a typed host; only Ollama/LM Studio accept one. `is_private` is true only for a local provider on a loopback host (a LAN Ollama counts as leaving the PC, for S4). Claude: `beta.messages.create` with `fallbacks="default"` only on models that support it (not Haiku), effort medium, max_tokens 8000 non-streaming; cost from the model that answered. Next: T3.
- L5 — T3 done: `app/assistant_session.py` (config `STORAGE/assistant.json` with provider, model, base_url, cloud_ok only; clip context up to 12 clips / 12000 chars; 3 JPEG frames 512 px of the first video clip) and routes in `main.py`: GET/PUT `/api/assistant/config`, PUT/DELETE `/api/assistant/key`, POST `/api/assistant/consent`, `/api/assistant/test`, `/api/assistant/chat`. Consent is per cloud provider and enforced by the server (409 `consent_required`); a LAN Ollama also needs it. Provider errors return 502 with the scrubbed message. Next: T4 UI.
- L6 — T4 done: `static/js/assistant.js` (panel `#ai-chat` from `#btn-assistant`, settings view, consent via confirmBox, cost line), `assistant_logic.js` (pure helpers), `css/assistant.css`, palette command. e2e found and fixed: the "Clave guardada" note was wiped by the re-render; a declined consent left the unsent message in the chat (now it goes back to the input).
- L7 — T5 done: `anthropic>=2.25,<3` in requirements.txt, `collect_all("anthropic")` in the spec, notices rows (Apache-2.0 / MIT / BSD-3-Clause / PSF, no GPL), `.deb` Recommends libsecret-tools. Full suites green. Next: ask the user about publishing 1.0.23 and the optional real-key test.
