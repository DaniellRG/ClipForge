// Pure helpers of the AI assistant panel (no DOM), tested with node --test.

export const MAX_CLIPS = 12;

export const QUICK_PROMPTS = [
  { label: 'Ideas de títulos', text: 'Dame 8 ideas de títulos cortos y llamativos para estos clips, en español.' },
  { label: 'Ganchos', text: 'Proponé 5 ganchos para los primeros 3 segundos: qué decir o mostrar para que no pasen de largo.' },
  { label: '¿Qué corto?', text: '¿Qué partes cortarías para que el clip sea más dinámico? Decime el segundo de inicio y de fin de cada corte.' },
  { label: '¿Qué clip conviene más?', text: '¿Cuál de estos clips conviene más publicar y por qué? Ordenalos del mejor al peor.' },
];

// Source range of each video clip: the selected one, or all of them in timeline order.
export function chatClips(clips, selId) {
  const videos = (clips || []).filter(c => c.type === 'video' && c.asset != null);
  const picked = videos.find(c => c.id === selId);
  const list = picked ? [picked] : [...videos].sort((a, b) => a.start - b.start);
  return list.slice(0, MAX_CLIPS).map((c, i) => ({
    asset_id: c.asset, start: c.in || 0, end: (c.in || 0) + c.dur * (c.speed || 1), name: `Clip ${i + 1}`,
  }));
}

export function costLabel(out) {
  const u = (out && out.usage) || {};
  const tokens = `${(u.input || 0) + (u.output || 0)} tokens`;
  if (out && out.free) return out.private === false ? `Servidor en red · ${tokens}` : `Gratis, en tu PC · ${tokens}`;
  if (!out || out.cost == null) return `${tokens} (el precio depende del modelo)`;
  if (out.cost < 0.0001) return `≈ US$ 0.0001 o menos · ${tokens}`;
  return `≈ US$ ${out.cost.toFixed(4)} · ${tokens}`;
}

export function privacyLine({ private: priv, label }) {
  return priv
    ? `Con ${label} no sale nada de tu PC.`
    : `Se envía a ${label} tu pedido, el historial reciente de este chat, las transcripciones y, si lo marcas, hasta 3 cuadros.`;
}

// The newest messages that fit, starting with a user turn (what the server expects).
export function trimHistory(msgs, max = 40) {
  let out = msgs.slice(-max);
  while (out.length && out[0].role !== 'user') out = out.slice(1);
  // Keep full answers on screen. Only resend complete pairs within the API limit.
  const history = [];
  for (const msg of out) {
    if (msg.role === 'user') {
      history.push(msg);
      continue;
    }
    const content = (msg.content || '').trim();
    if (!content) history.pop();
    else history.push({ role: 'assistant', content: [...content].slice(0, 8000).join('') });
  }
  return history;
}

// ---------- agent rounds (tool calling) ----------
export const MAX_ROUNDS = 15;
const MAX_CALLS_PER_TURN = 20, MAX_TOOL_RESULT = 20000;
const TOOL_NAME = /^[a-z][a-z0-9_]{1,40}$/;

// The assistant turn to send back next round. Ids and names the server would reject are replaced, and then
// Claude's raw blocks no longer match the calls, so they are dropped.
export function toolTurn(out, round) {
  const given = (out.tool_calls || []).slice(0, MAX_CALLS_PER_TURN);
  const calls = given.map((c, i) => ({
    id: typeof c.id === 'string' && c.id && c.id.length <= 100 ? c.id : `call_${round}_${i}`,
    name: TOOL_NAME.test(c.name || '') ? c.name : 'unknown_tool',
    args: c.args && typeof c.args === 'object' && !Array.isArray(c.args) ? c.args : {},
    bad_args: !!c.bad_args,
  }));
  const turn = { role: 'assistant', content: out.reply || '', tool_calls: calls.map(({ id, name, args }) => ({ id, name, args })) };
  const intact = given.length === (out.tool_calls || []).length && calls.every((c, i) => c.id === given[i].id && c.name === given[i].name);
  if (Array.isArray(out.raw) && intact) turn.raw = out.raw;
  return { turn, calls };
}

export function toolResult(call, result) {
  return { role: 'tool', tool_call_id: call.id, name: call.name, content: JSON.stringify(result).slice(0, MAX_TOOL_RESULT) };
}

// What later turns remember of a run: the reply plus the changes made, since tool rounds are not resent.
export function runMemory(reply, actions) {
  const text = (reply || '').trim();
  if (!actions.length) return text;
  const note = `[Cambios que hice en el proyecto: ${actions.join(' · ')}]`;
  return text ? `${text}\n\n${note}` : note;
}

// Running total of the rounds of one run, in the shape costLabel reads.
export function addCost(total, out) {
  const u = out.usage || {};
  if (!total) return { usage: { input: u.input || 0, output: u.output || 0 }, cost: out.cost ?? null, free: !!out.free, private: out.private };
  return {
    usage: { input: total.usage.input + (u.input || 0), output: total.usage.output + (u.output || 0) },
    cost: total.cost == null || out.cost == null ? null : total.cost + out.cost,
    free: total.free && !!out.free,
    private: out.private,
  };
}

// ---------- what the agent reads about a clip ----------
const r2 = n => Math.round(n * 100) / 100;
const TRANSCRIPT_BUDGET = 14000;

// Source seconds of the clip's media that fall inside the clip, as timeline seconds.
export function timesInClip(clip, times) {
  const speed = clip.speed || 1, end = clip.start + clip.dur;
  return (times || []).map(t => clip.start + (t - (clip.in || 0)) / speed)
    .filter(t => t >= clip.start - 1e-6 && t <= end + 1e-6).map(r2);
}

// The phrases said inside the clip, clamped to it, in timeline seconds; cut short to fit one tool result.
export function clipTranscript(clip, segments) {
  const speed = clip.speed || 1, a = clip.start, b = clip.start + clip.dur;
  const at = ms => clip.start + (ms / 1000 - (clip.in || 0)) / speed;
  const out = [];
  let size = 0, truncated = false;
  for (const s of segments || []) {
    const text = (s.text || '').trim();
    if (!text || at(s.end_ms) <= a || at(s.start_ms) >= b) continue;
    const seg = { start: r2(Math.max(a, at(s.start_ms))), end: r2(Math.min(b, at(s.end_ms))), text: text.slice(0, 300) };
    size += JSON.stringify(seg).length + 1;
    if (size > TRANSCRIPT_BUDGET) { truncated = true; break; }
    out.push(seg);
  }
  return truncated ? { segments: out, truncated } : { segments: out };
}

// ---------- model picker ----------
export function modelOptions(list, freeOnly) {
  const free = new Set(list.free || []);
  return (list.models || []).filter(m => !freeOnly || free.has(m))
    .map(m => ({ value: m, label: free.has(m) ? `${m} · Gratis` : m }));
}

// The model to use after listing: the current one when the provider offers it, otherwise the suggested one.
export function pickModel(current, list) {
  if (current && (list.models || []).includes(current)) return current;
  return list.suggested || (list.models || [])[0] || current;
}

// ---------- token meter ----------
// Cautious context sizes when the provider does not list them (local servers default to small windows).
const CONTEXT_DEFAULT = { claude: 1000000, gemini: 1000000, openai: 400000, openrouter: 128000, ollama: 8192, lmstudio: 8192 };

export function contextWindow(pid, model, list) {
  const listed = list && list.context && list.context[model];
  return listed || CONTEXT_DEFAULT[pid] || 128000;
}

const thousands = n => String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, '.');

// How full the conversation is: `used` = tokens of the last exchange (what the next request resends).
export function tokenMeter({ used = 0, spent = 0, window = 128000, limited = false }) {
  const raw = window > 0 ? (used / window) * 100 : 0;
  const pct = Math.min(100, raw >= 10 ? Math.round(raw) : Math.round(raw * 10) / 10);
  const level = limited || pct >= 90 ? 'full' : pct >= 70 ? 'warn' : 'ok';
  let label = `La conversación usa ${thousands(used)} de ${thousands(window)} tokens (${String(pct).replace('.', ',')} %).`;
  if (limited) label = 'Llegaste al límite de pedidos de este modelo. El límite se reinicia solo en un rato; mientras, podés elegir otro modelo.';
  else if (level === 'full') label += ' Limpiá la conversación (papelera) para seguir con espacio.';
  if (spent) label += ` En total este chat gastó ${thousands(spent)} tokens.`;
  return { pct, level, label };
}
