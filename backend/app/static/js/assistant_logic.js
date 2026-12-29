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
