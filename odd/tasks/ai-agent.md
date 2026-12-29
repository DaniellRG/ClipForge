# AI assistant, stage C: the chat can edit (target 1.0.24)

Objective: the same assistant chat can also act on the project with the editor's own tools when the user asks, and only then. Branch `feat/ai-agent` (from `feat/ai-assistant`). Delivery: ask-on-risk. Test runner: pytest (`backend/tests`), node --test (`backend/tests/js`), e2e `tests/e2e/browser_flow.py`.

## Specs

- **S1 One normal chat.** User (L2): "busco que uno pueda charlar normal con la IA si uno quiere que haga las cosas se lo pide si unnno no quiere que lo haga lo hace uno mismo osea que se pueda tener una connnversacion nromal como la estamos tenienndo ahora, y si yo le pido que haga todo que lo haga si pido que hagas algunas cositas y yo me encargo de lo demas". No agent mode switch: the model decides from the request whether to answer or to use tools.
- **S2 It can do everything the editor does.** User (L1): "pueda realizar todo lo que le pida dentro del prorama ... mira este clip quiero que lo Edites de la mejor manera que de risa o coloca cosas sereas crear la voz le coloca voz, subtitulos, mira las ecenas ... que yo le pida todo y ella automáticamente lo haga y si lo mejora mejor y mejora todo etc o crear clip mejores". Tools cover cuts, silences, retakes, captions and their style, texts, voice-over, sound effects, zoom, reframe, clean voice, filters, effects, speed, fades, volume, aspect, layout, auto pace, scenes, strong moments, transcript, best clips.
- **S3 It acts by itself, safely.** It does what it was asked without asking per step. Everything it changes in one request undoes with one step («Deshacer lo de la IA», also Ctrl+Z). It never exports, publishes, deletes files or touches other projects. Each change is listed in the chat. A Stop button ends a run.
- **S4 Honest limits.** Only tools the editor has; a model without tool support keeps chatting and says it cannot edit; provider errors keep the chat usable.
- **S5 Cost.** The chat shows the total approximate cost of a run.
- **S6 Tests.** Fake provider, no network: tool-call request/response shapes for Claude and Chat Completions, the tool executor, one-step undo, the Stop button, e2e of a run.

## Contract between backend and panel

- Neutral messages sent to `POST /api/assistant/chat`: `{role:'user'|'assistant', content}`, assistant turns may carry `tool_calls:[{id, name, args}]`, tool results are `{role:'tool', tool_call_id, name, content}` (content is a short JSON string).
- The panel sends `tools:[{name, description, parameters}]` (JSON Schema object). The backend validates names `^[a-z][a-z0-9_]{1,40}$`, at most 48 tools, and passes them to the provider.
- The reply adds `tool_calls:[{id, name, args}]` (empty when the model only talks).

## Tasks

- [x] T1 — S1, S4, S6: backend tool calling for Claude (SDK `tools`, `tool_use`/`tool_result`) and Chat Completions (`tools`, `tool_calls`, role `tool`), neutral message validation, fallback when a model rejects tools + tests. Route: inline.
- [x] T2 — S2, S3, S6: `static/js/agent_tools.js` tool catalog + executor over existing editor functions, argument validation and clamping + node tests. Route: delegated (parallel with T1, disjoint files).
- [x] T3 — S1, S3, S5: agent loop in the panel (up to 15 rounds), action list in the chat, «Deshacer lo de la IA» as one undo step, Stop, total cost + e2e with a fake provider. Route: inline.
- [ ] T4 — S2: inspection tools (project summary, transcript, scenes, strong moments, best clips) and the system prompt with editing recipes (funny, serious) + tests. Route: inline.
- [ ] T5 — full suites, docs, feature doc close. Route: inline.

## Log

- L1 (2026-12-29, user, verbatim): "ok ok, pero quiero que si voy a utilzar la IA Agentica, pueda realizar todo lo que le pida dentro del prorama y de videos que yo le pueda decir mira este clip quiero que lo Edites de la mejor manera que de risa o coloca cosas sereas crear la voz le coloca voz, subtitulos, mira las ecenas, si me enteindes a lo que quiero llegar que yo le pida todo y ella automáticamente lo haga y si lo mejora mejor y mejora todo etc o crear clip mejores etc si me entiedes"
- L2 (2026-12-29, user, verbatim): "ok ok, busco que uno pueda charlar normal con la IA si uno quiere que haga las cosas se lo pide si unnno no quiere que lo haga lo hace uno mismo osea que se pueda tener una connnversacion nromal como la estamos tenienndo ahora, y si yo le pido que haga todo que lo haga si pido que hagas algunas cositas y yo me encargo de lo demas y asi etc si me enteides"
- L3 — Mapping of the editor (explorer): headless paths exist for every feature; dialog-only ones (silences, retakes, auto zoom, auto pace, voice-over, layouts stack/two, follow subject) are reached through their inner helpers (`silenceCuts`, `findRetakes`/`takeCuts`, `zoomKeys`, `pacingPlan`, `/api/tts` + `placeAssetClip`). Undo groups with `snapshot()` + `change(fn,{snap:false})`, or by trimming `S.undo` back to the length before the run. Follow subject and stack/two layouts need boxes the model cannot pick: left out of v1.
- L4 (2026-12-29): T1 GREEN. `assistant.clean_messages`/`clean_tools`, Claude `tools`/`tool_use`/`tool_result` with `raw` replay, Chat Completions `tools`/`tool_calls`/role `tool`, retry without tools on HTTP 400 (`tools_unsupported`). Endpoint keeps the stage B caps (40 chat turns, 8000 chars per user message); tool rounds ride on top up to 120 messages. Checks: pytest 1293 passed (1 deselected Windows mutex), node 404.
- L5 (2026-12-29): T2 by a delegated writer: 21 edit tools in `agent_schema.js` + `runTool` in `agent_tools.js`, 11 node tests. Job-based tools (silences, retakes, captions, TTS, zoom, reframe, effects) not run yet; T3 e2e covers them. Some tools push several undo steps, so T3 trims `S.undo` to its length before the run. `ctx.signal` stops between tools, not inside `add_captions`/`reframe`/`add_sound_effect`.
- L6 (2026-12-29): T3 done. Panel loop up to 15 rounds (`MAX_ROUNDS`), 40 tool calls per run, checkbox «Puede editar el proyecto cuando se lo pidas» (on by default; off sends no tools), live action list (✓/✗), «Detener» (AbortController, honored between tools and after each reply), «Deshacer lo de la IA» (run grouped into one undo step via `S.undo.lastIndexOf(before)`), total cost over every round. Clips, frames and tools stay fixed across rounds so Claude's replayed thinking sees an unchanged prefix. Added read tool `get_project` (ids and times) and the backend `AGENT` system text (edit only when asked). Later turns remember the changes through `runMemory`. Checks: node 410, assistant pytest 65, e2e 195/195. Not covered by e2e: Stop timing (racy with an instant fake provider).
