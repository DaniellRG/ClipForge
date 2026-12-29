// AI assistant chat panel: talks to the provider chosen in its settings and knows the clips.
// Keys are sent once to the backend (system secure store) and never read back.
import { S, undo as undoStep } from './store.js';
import { api } from './api.js';
import { h, icon, hydrate, toast, confirmBox, labelFor } from './util.js';
import { chatClips, costLabel, privacyLine, QUICK_PROMPTS, trimHistory, modelOptions, pickModel, tokenMeter, contextWindow, toolTurn, toolResult, runMemory, addCost, MAX_ROUNDS } from './assistant_logic.js';
import { TOOLS, READ_TOOLS, MAX_CALLS_PER_RUN } from './agent_schema.js';
import { runTool } from './agent_tools.js';

let ui = null;
let cfg = null;
const conversations = new Map();
let active = null;
let busy = false;
let configRevision = 0;
const modelLists = new Map(); // provider id → last model listing of this session
let running = null; // AbortController of the agent run in progress

// Where each provider's API key comes from; a paid chat plan (Plus, Pro, Advanced) does not include the API.
const KEY_HELP = {
  claude: 'Sacala en platform.claude.com → API Keys. Se paga aparte de Claude Pro o Max, con crédito cargado en la consola.',
  openai: 'Sacala en platform.openai.com → API keys. Se paga aparte de ChatGPT Plus, con crédito en la cuenta de la API.',
  gemini: 'Sacala gratis en aistudio.google.com → Get API key. Tiene un uso gratuito con límites.',
  openrouter: 'Sacala en openrouter.ai → Keys. Una sola API key da acceso a cientos de modelos.',
};
const LOCAL_HELP = {
  ollama: 'Necesitás Ollama instalado y abierto (se descarga gratis de ollama.com) y un modelo bajado, por ejemplo con «ollama pull llama3.2». Después tocá «Probar conexión» para elegirlo.',
  lmstudio: 'Necesitás LM Studio instalado (gratis en lmstudio.ai), un modelo descargado y su servidor local encendido.',
};

const providerOf = id => (cfg && cfg.providers.find(p => p.id === id)) || null;
const current = () => providerOf(cfg && cfg.provider);

async function loadConfig(options) {
  const revision = ++configRevision;
  const next = await api('/api/assistant/config', options);
  if (revision !== configRevision || busy) return false;
  cfg = next;
  return true;
}

function updateClearButton() {
  ui.clear.disabled = busy || (!ui.log.children.length && !ui.input.value);
}

function setPrivacy() {
  const p = current();
  if (!p) return;
  const destination = [p.id, cfg.base_url || p.base_url];
  const id = JSON.stringify(destination);
  if (active?.id !== id) {
    if (active) {
      active.draft = ui.input.value;
      active.frames = ui.frames.checked;
      active.nodes = Array.from(ui.log.children);
    }
    if (!conversations.has(id)) conversations.set(id, { id, destination, history: [], nodes: [], draft: '', frames: false, meter: { used: 0, spent: 0, limited: false } });
    active = conversations.get(id);
    ui.log.replaceChildren(...active.nodes);
    ui.input.value = active.draft;
    ui.frames.checked = active.frames;
    ui.empty.hidden = ui.log.children.length > 0;
    ui.log.scrollTop = ui.log.scrollHeight;
    updateClearButton();
  }
  ui.who.textContent = p.label + (cfg.model ? ` · ${cfg.model}` : '');
  drawMeter();
  ui.privacy.textContent = privacyLine({ private: p.private, label: p.label });
  ui.privacy.classList.toggle('cloud', !p.private);
}

// The ring in the header: how much of the model's context this chat uses, red when full or rate limited.
function drawMeter() {
  const p = current();
  if (!ui || !active || !p) return;
  const m = tokenMeter({ ...active.meter, window: contextWindow(p.id, cfg.model, modelLists.get(p.id)) });
  ui.meter.style.setProperty('--mp', String(active.meter.limited ? 100 : Math.max(m.pct, active.meter.used ? 3 : 0)));
  ui.meter.className = 'ai-meter ' + m.level;
  ui.meter.title = m.label;
  ui.meter.setAttribute('aria-label', m.label);
}

function meterAfter(chat, out, error) {
  if (error) { if (error.status === 429) chat.meter.limited = true; }
  else {
    const u = out.usage || {};
    chat.meter.used = (out.last && out.last.input + out.last.output) || (u.input || 0) + (u.output || 0);
    chat.meter.spent += (u.input || 0) + (u.output || 0);
    chat.meter.limited = false;
  }
  if (chat === active) drawMeter();
}

async function clearChat() {
  const chat = active;
  if (!chat || busy || !(await confirmBox('¿Limpiar conversación?',
    'Se borrarán los mensajes y el borrador de este chat. Los otros chats se conservarán.', 'Limpiar'))) return;
  if (chat !== active || busy) return;
  conversations.delete(chat.id);
  active = null;
  setPrivacy();
  ui.input.focus();
}

function bubble(role, text, meta, extra = null) {
  const b = h('div', { class: 'ai-msg ' + role },
    h('div', { class: 'ai-text' }, text),
    meta ? h('div', { class: 'ai-meta' }, h('span', { class: 'ai-cost' }, meta),
      role === 'assistant' ? h('button', { class: 'btn sm', type: 'button', title: 'Copiar respuesta',
        onClick: () => navigator.clipboard && navigator.clipboard.writeText(text).then(() => toast('Respuesta copiada.')) }, icon('copy')) : null,
      extra) : null);
  ui.log.append(b);
  ui.empty.hidden = true;
  ui.log.scrollTop = ui.log.scrollHeight;
  return b;
}

async function askConsent(label) {
  return confirmBox(`¿Mandar datos a ${label}?`,
    `Para responder, ${label} necesita tu pedido, el historial reciente de este chat, la transcripción de los clips y, si lo marcas, hasta 3 cuadros. `
    + 'Eso sale de tu PC hacia sus servidores y puede tener costo en tu cuenta. Te lo pregunto una sola vez; '
    + 'el aviso queda siempre arriba del chat. Con Ollama o LM Studio en tu PC no sale nada.', 'Sí, enviar');
}

// One request; the first one may need the person's consent for a cloud provider. null = declined.
async function ask(body, p) {
  try {
    return await api('/api/assistant/chat', { body });
  } catch (e) {
    if (e.status !== 409 || !(e.data && e.data.consent_required)) throw e;
    if (!(await askConsent(p.label))) return null;
    await api('/api/assistant/consent', { body: { provider: p.id } });
    cfg.cloud_ok = [...cfg.cloud_ok, p.id];
    return api('/api/assistant/chat', { body });
  }
}

function actionItem(list, ok, text) {
  list.append(h('li', { class: ok ? 'ok' : 'err' }, h('span', { 'aria-hidden': 'true' }, ok ? '✓ ' : '✗ '), text));
  ui.log.scrollTop = ui.log.scrollHeight;
}

// The whole run is one undo step: drop the steps the tools pushed after the state the run started from.
function groupUndo(before) {
  if (JSON.stringify(S.p) === before) return false;
  const i = S.undo.lastIndexOf(before);
  if (i >= 0) S.undo.splice(i + 1);
  return i >= 0;
}

function undoButton(before, pid) {
  const btn = h('button', { class: 'btn sm ai-undo', type: 'button', onClick: () => {
    if (S.pid !== pid || S.undo[S.undo.length - 1] !== before) {
      return toast('Después hubo otros cambios: usá Deshacer (Ctrl+Z) paso a paso.', 'err');
    }
    undoStep();
    btn.disabled = true;
    toast('Deshice los cambios de la IA.');
  } }, 'Deshacer lo de la IA');
  return btn;
}

function setBusy(on, agent = false) {
  busy = on;
  ui.gear.disabled = ui.send.disabled = ui.edits.disabled = on;
  ui.stop.hidden = !(on && agent);
  ui.stop.disabled = false;
  updateClearButton();
}

async function send(text) {
  text = (text || '').trim();
  if (!text || busy) return;
  const p = current();
  if (!p) return;
  if (!cfg.model) { openSettingsView(); return toast('Elegí un modelo antes de preguntar.', 'err'); }
  const chat = active;
  if (!chat || chat.destination[0] !== p.id || chat.destination[1] !== (cfg.base_url || p.base_url)) return;
  ++configRevision; // Discard pending configuration reads, even if they outlive this reply.
  const agent = ui.edits.checked && !!S.p;
  const ctl = agent ? new AbortController() : null;
  running = ctl;
  setBusy(true, agent);
  const mine = bubble('user', text);
  ui.input.value = '';
  const wait = h('div', { class: 'ai-msg assistant pending' }, h('div', { class: 'ai-text' }, 'Pensando…'));
  ui.log.append(wait); ui.log.scrollTop = ui.log.scrollHeight;
  const status = msg => { wait.firstChild.textContent = msg; };
  // Clips, frames and tools stay the same every round, so the model sees one consistent conversation.
  const body = {
    destination: chat.destination,
    messages: trimHistory([...chat.history, { role: 'user', content: text }]),
    clips: chatClips(S.p ? S.p.clips : [], S.sel),
    include_frames: ui.frames.checked,
    ...(agent ? { tools: TOOLS } : {}),
  };
  const pid = S.pid, before = agent ? JSON.stringify(S.p) : null;
  const done = [];
  let list = null, total = null, last = {}, out = null, calls = 0, msgs = body.messages, stopped = false, limit = false;
  try {
    for (let round = 0; round < MAX_ROUNDS; round++) {
      out = await ask({ ...body, messages: msgs }, p);
      if (!out) { wait.remove(); mine.remove(); ui.input.value = text; ui.empty.hidden = ui.log.children.length > 0; return; }
      total = addCost(total, out);
      last = out.usage || {};
      if (ctl && ctl.signal.aborted) { stopped = true; break; }
      if (!agent || !(out.tool_calls || []).length) break;
      if (out.tools_unsupported) break;
      if (!list) { list = h('ul', { class: 'ai-actions', 'aria-label': 'Cambios de la IA' }); ui.log.insertBefore(list, wait); }
      const { turn, calls: todo } = toolTurn(out, round);
      const results = [];
      for (const call of todo) {
        let res;
        if (ctl.signal.aborted) res = { ok: false, error: 'Detenido.' };
        else if (S.pid !== pid) res = { ok: false, error: 'Se cambió de proyecto; no hice más cambios.' };
        else if (call.bad_args) res = { ok: false, error: 'Los argumentos no eran un JSON válido.' };
        else if (++calls > MAX_CALLS_PER_RUN) res = { ok: false, error: `Ya hice ${MAX_CALLS_PER_RUN} cambios en este pedido; no hago más.` };
        else {
          status(`Trabajando: ${call.name.replace(/_/g, ' ')}…`);
          res = await runTool(call.name, call.args, { signal: ctl.signal });
        }
        if (res.ok && !READ_TOOLS.has(call.name) && call.name !== 'select_clip') done.push(res.summary);
        if (call.name !== 'get_project' || !res.ok) actionItem(list, res.ok, res.ok ? res.summary : `${call.name}: ${res.error}`);
        results.push(toolResult(call, res));
      }
      msgs = [...msgs, turn, ...results];
      if (ctl.signal.aborted) { stopped = true; break; }
      if (round === MAX_ROUNDS - 1) limit = true;
      status('Pensando…');
    }
    wait.remove();
    let reply = stopped ? 'Detenido. Los cambios hechos hasta acá quedan aplicados.' : (out.reply || '').trim();
    if (!reply && limit) reply = 'Llegué al límite de pasos de un pedido. Decime si sigo.';
    if (!reply) reply = done.length ? 'Listo.' : '(sin respuesta)';
    chat.history = trimHistory([...body.messages, { role: 'assistant', content: runMemory(stopped ? reply : (out.reply || ''), done) }]);
    const grouped = agent && S.pid === pid && groupUndo(before);
    meterAfter(chat, { usage: total.usage, last: { input: last.input || 0, output: last.output || 0 } });
    if (active !== chat) return;
    const sent = out.sent && out.sent.clips ? ` · ${out.sent.clips} clip${out.sent.clips > 1 ? 's' : ''}` + (out.sent.frames ? `, ${out.sent.frames} cuadros` : '') : '';
    const note = out.tools_unsupported ? ' · este modelo no puede editar' : '';
    bubble('assistant', reply, costLabel(total) + sent + note, grouped ? undoButton(before, pid) : null);
  } catch (e) {
    wait.remove();
    if (agent && S.pid === pid) groupUndo(before);
    if (total) meterAfter(chat, { usage: total.usage, last: { input: last.input || 0, output: last.output || 0 } });
    meterAfter(chat, null, e);
    bubble('error', e.message);
  } finally {
    running = null;
    setBusy(false);
    if (!ui.panel.hidden) ui.input.focus();
  }
}

// ---------- settings view ----------
function openSettingsView() {
  ui.clear.hidden = true;
  ui.chat.hidden = true; ui.settings.hidden = false;
  renderSettings();
}

function closeSettingsView() {
  ui.clear.hidden = false;
  ui.settings.hidden = true; ui.chat.hidden = false;
  setPrivacy();
  ui.input.focus();
}

function renderSettings(note = null) {
  const p = current();
  const status = h('p', { class: 'hint ai-status', role: 'status', 'aria-live': 'polite' });
  const say = (msg, kind = '') => { status.textContent = msg; status.className = 'hint ai-status ' + kind; };
  if (note) say(note.msg, note.kind);
  const provider = h('select', { id: 'ai-provider' }, cfg.providers.map(x => h('option', { value: x.id, selected: x.id === cfg.provider },
    x.label + (x.local ? ' (local, gratis)' : ''))));
  const model = h('input', { id: 'ai-model', type: 'text', value: cfg.model || '', placeholder: 'Nombre del modelo', maxlength: '200' });
  const picker = h('select', { id: 'ai-model-list', 'aria-label': 'Modelos disponibles' });
  const freeOnly = h('input', { type: 'checkbox', id: 'ai-free-only' });
  const pickerRow = h('div', { class: 'ai-picker', hidden: true }, picker,
    h('label', { class: 'row small', for: 'ai-free-only' }, freeOnly, h('span', {}, 'Solo gratis')));
  const fillPicker = () => {
    const list = modelLists.get(provider.value);
    pickerRow.hidden = !list || !list.models.length;
    if (pickerRow.hidden) return;
    const opts = modelOptions(list, freeOnly.checked);
    picker.replaceChildren(h('option', { value: '' }, opts.length ? `Elegí un modelo (${opts.length})` : 'No hay modelos gratis en esta lista'),
      ...opts.map(o => h('option', { value: o.value, selected: o.value === model.value }, o.label)));
  };
  picker.onchange = () => { if (picker.value) { model.value = picker.value; save().catch(e => say(e.message, 'err')); } };
  freeOnly.onchange = fillPicker;
  const base = h('input', { id: 'ai-base', type: 'text', value: cfg.base_url || (p.local ? p.base_url : ''), placeholder: p.base_url });
  const key = h('input', { id: 'ai-key', type: 'password', autocomplete: 'off', spellcheck: 'false',
    placeholder: p.has_key ? 'API key guardada (pegá otra para cambiarla)' : 'Pegá tu API key' });
  const save = async () => {
    return loadConfig({ method: 'PUT', body: { provider: provider.value, model: model.value, base_url: providerOf(provider.value).local ? base.value : '' } });
  };
  provider.onchange = async () => {
    const np = providerOf(provider.value);
    try { if (!await loadConfig({ method: 'PUT', body: { provider: np.id, model: np.model || '' } })) return; } catch (e) { return say(e.message, 'err'); }
    renderSettings();
  };
  const saveKey = async () => {
    if (!key.value.trim()) return say('Pegá la API key primero.', 'err');
    try {
      await api('/api/assistant/key', { method: 'PUT', body: { provider: provider.value, key: key.value.trim() } });
      key.value = '';
      if (!await loadConfig()) return;
      renderSettings({ msg: 'API key guardada en el almacén seguro del sistema.', kind: 'ok' });
    } catch (e) { say(e.message, 'err'); }
  };
  const deleteKey = async () => {
    try { await api(`/api/assistant/key?provider=${provider.value}`, { method: 'DELETE' }); if (await loadConfig()) renderSettings({ msg: 'API key borrada.', kind: 'ok' }); } catch (e) { say(e.message, 'err'); }
  };
  const probe = async () => {
    say('Probando…');
    try {
      if (!await save()) return;
      const r = await api('/api/assistant/test', { body: { provider: provider.value } });
      modelLists.set(provider.value, r);
      const before = model.value, chosen = pickModel(before, r);
      model.value = chosen;
      fillPicker();
      if (chosen !== before) await save();
      const free = r.free && r.free.length && !p.local ? `, ${r.free.length} gratis` : '';
      say(`Conexión correcta: ${r.models.length} modelo${r.models.length === 1 ? '' : 's'} para chatear${free}.`
        + (chosen !== before ? ` Elegí ${chosen}; podés cambiarlo en la lista.` : ''), 'ok');
    } catch (e) { say(e.message, 'err'); }
  };
  const done = async () => {
    try { if (await save()) closeSettingsView(); } catch (e) { say(e.message, 'err'); }
  };
  const f = (label, el) => h('div', { class: 'f nov' }, labelFor(label, el), el);
  ui.settings.replaceChildren(
    h('div', { class: 'ai-sec' },
      f('Proveedor', provider),
      p.local
        ? h('div', {}, f('Dirección del servidor', base), h('p', { class: 'hint' }, LOCAL_HELP[p.id]))
        : h('div', {}, f(`API key de ${p.label}`, key),
          h('div', { class: 'row' }, h('button', { class: 'btn sm', type: 'button', onClick: saveKey }, 'Guardar API key'),
            p.has_key ? h('button', { class: 'btn sm', type: 'button', onClick: deleteKey }, 'Borrar API key') : null,
            h('span', { class: 'small muted' }, p.has_key ? 'Hay una API key guardada.' : 'Sin API key todavía.')),
          h('p', { class: 'hint' }, 'La API key se guarda en el almacén seguro del sistema, nunca en el proyecto ni en los registros.'),
          KEY_HELP[p.id] ? h('p', { class: 'hint' }, KEY_HELP[p.id]) : null),
      f('Modelo', model), pickerRow,
      h('div', { class: 'row mt' },
        h('button', { class: 'btn', type: 'button', id: 'ai-test', onClick: probe }, 'Probar conexión'),
        h('span', { class: 'spacer' }),
        h('button', { class: 'btn pri', type: 'button', onClick: done }, 'Listo')),
      status,
      p.id === 'claude' ? h('p', { class: 'hint' }, 'Claude Opus 5.6 necesita que tu organización guarde los datos 30 días. Si tu cuenta tiene retención cero, elegí claude-opus-5-5.') : null));
  hydrate(ui.settings);
  fillPicker();
}

// ---------- panel ----------
function build() {
  const btn = document.getElementById('btn-assistant');
  const clear = h('button', { class: 'x', type: 'button', id: 'ai-clear', title: 'Limpiar conversación',
    'aria-label': 'Limpiar conversación', onClick: clearChat }, icon('trash'));
  const close = h('button', { class: 'x', type: 'button', title: 'Cerrar', 'aria-label': 'Cerrar', onClick: () => toggle(false) }, icon('x'));
  const gear = h('button', { class: 'x', type: 'button', id: 'ai-gear', title: 'Configurar proveedor', 'aria-label': 'Configurar proveedor', onClick: () => (ui.settings.hidden ? openSettingsView() : closeSettingsView()) }, icon('gear'));
  const who = h('span', { class: 'small muted ai-who' });
  const meter = h('span', { class: 'ai-meter ok', id: 'ai-meter', role: 'img', tabindex: '0',
    onClick: () => toast(meter.title), onKeydown: e => { if (e.key === 'Enter') toast(meter.title); } });
  const privacy = h('p', { class: 'ai-privacy small' });
  const log = h('div', { class: 'ai-log', role: 'log', 'aria-live': 'polite', 'aria-label': 'Conversación' });
  const empty = h('p', { class: 'hint ai-empty' }, 'Pregunta por el clip seleccionado o por los primeros 12 videos de la línea de tiempo.');
  const input = h('textarea', { id: 'ai-input', rows: '2', maxlength: '8000', placeholder: 'Escribí tu pregunta…', 'aria-label': 'Tu pregunta',
    onInput: updateClearButton,
    onKeydown: e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(input.value); } } });
  const frames = h('input', { type: 'checkbox', id: 'ai-frames' });
  const edits = h('input', { type: 'checkbox', id: 'ai-edits', checked: true });
  const stop = h('button', { class: 'btn', type: 'button', id: 'ai-stop', hidden: true, title: 'Detener a la IA',
    onClick: () => { if (running) { running.abort(); stop.disabled = true; } } }, 'Detener');
  const sendBtn = h('button', { class: 'btn pri', type: 'button', id: 'ai-send', title: 'Enviar (Enter)', 'aria-label': 'Enviar', onClick: () => send(input.value) }, icon('send'));
  const chips = h('div', { class: 'ai-quick' }, QUICK_PROMPTS.map(q => h('button', { class: 'chip', type: 'button', onClick: () => send(q.text) }, q.label)));
  const chat = h('div', { class: 'ai-chat-view' }, log, empty, chips,
    h('div', { class: 'ai-compose' }, input, stop, sendBtn),
    h('label', { class: 'row small', for: 'ai-edits' }, edits, h('span', {}, 'Puede editar el proyecto cuando se lo pidas')),
    h('label', { class: 'row small', for: 'ai-frames' }, frames, h('span', {}, 'Incluir 3 cuadros del clip (el modelo tiene que ver imágenes)')));
  const settings = h('div', { class: 'ai-settings', hidden: true });
  const panel = h('div', { id: 'ai-chat', class: 'ai-panel', role: 'dialog', 'aria-label': 'Asistente IA', hidden: true },
    h('div', { class: 'ai-head' }, icon('chat'), h('b', {}, 'Asistente'), who, meter, h('span', { class: 'spacer' }), clear, gear, close),
    privacy, chat, settings);
  document.body.append(panel);
  hydrate(panel);
  ui = { btn, panel, who, meter, privacy, log, empty, input, frames, edits, stop, send: sendBtn, chat, settings, clear, gear };
  panel.addEventListener('keydown', e => { if (e.key === 'Escape') { e.stopPropagation(); toggle(false); } });
}

export async function toggle(open) {
  if (!ui) build();
  const show = open == null ? ui.panel.hidden : open;
  if (!show) { ++configRevision; ui.panel.hidden = true; ui.btn.setAttribute('aria-expanded', 'false'); ui.btn.focus(); return; }
  if (!busy) {
    try { if (!await loadConfig()) return; } catch (e) { return toast(e.message, 'err'); }
  }
  ui.panel.hidden = false; ui.btn.setAttribute('aria-expanded', 'true');
  setPrivacy();
  const p = current();
  if (!cfg.model || (!p.local && !p.has_key)) openSettingsView(); else { closeSettingsView(); }
}
