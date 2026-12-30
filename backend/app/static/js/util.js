export const $ = (s, r = document) => r.querySelector(s);
export const $$ = (s, r = document) => [...r.querySelectorAll(s)];
export const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
export const uid = () => Math.random().toString(36).slice(2, 10);
export const clone = o => JSON.parse(JSON.stringify(o));

export function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'style' && typeof v === 'object') for (const [sk, sv] of Object.entries(v)) { if (sk.startsWith('--')) el.style.setProperty(sk, sv); else el.style[sk] = sv; }
    else if (k === 'html') el.innerHTML = v;
    else if (k.startsWith('on')) el.addEventListener(k.slice(2).toLowerCase(), v);
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (const k of kids.flat(Infinity)) {
    if (k == null || k === false) continue;
    el.append(k.nodeType ? k : document.createTextNode(k));
  }
  return el;
}

const ICONS = {
  chev: 'M6 9l6 6 6-6', jobs: 'M4 6h3 M10 6h10 M4 12h3 M10 12h10 M4 18h3 M10 18h6', save: 'M5 4h11l3 3v13H5z M8 4v5h7V4 M8 20v-6h8v6', search: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14z M20 20l-4-4',
  download: 'M12 4v11 M7 11l5 5 5-5 M5 20h14', upload: 'M12 16V5 M7 9l5-5 5 5 M5 20h14',
  gear: 'M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z M19 12a7 7 0 0 0-.1-1.2l2-1.5-2-3.4-2.3 1a7 7 0 0 0-2-1.2L14.2 3h-4.4l-.4 2.7a7 7 0 0 0-2 1.2l-2.3-1-2 3.4 2 1.5a7 7 0 0 0 0 2.4l-2 1.5 2 3.4 2.3-1a7 7 0 0 0 2 1.2l.4 2.7h4.4l.4-2.7a7 7 0 0 0 2-1.2l2.3 1 2-3.4-2-1.5c.1-.4.1-.8.1-1.2z',
  help: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z M9.5 9.5a2.6 2.6 0 1 1 3.6 2.4c-.7.4-1.1.9-1.1 1.6 M12 17h.01',
  sparkle: 'M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z M18 16l.8 2.2L21 19l-2.2.8L18 22l-.8-2.2L15 19l2.2-.8z',
  skipback: 'M6 5v14 M19 5l-9 7 9 7z', skipfwd: 'M18 5v14 M5 5l9 7-9 7z', stepback: 'M15 5l-8 7 8 7z', stepfwd: 'M9 5l8 7-8 7z',
  play: 'M7 4l13 8-13 8z', pause: 'M8 5v14 M16 5v14', grid: 'M4 4h16v16H4z M4 9h16 M9 4v16',
  film: 'M4 5h16v14H4z M4 9h16 M4 15h16 M8 5v14 M16 5v14', type: 'M5 6V4h14v2 M12 4v16 M9 20h6',
  captions: 'M4 6h16v12H4z M8 11h3 M13 11h3 M8 14h8', shapes: 'M4 4h9v9H4z M17 8a4 4 0 1 1 0 .01 M9 21l4-7 4 7z',
  layers: 'M12 3l9 5-9 5-9-5z M3 13l9 5 9-5', scenes: 'M4 4h6v16H4z M14 4h6v7h-6z M14 15h6v5h-6z',
  fx: 'M5 19L17 7 M15 5l1-2 1 2 2 1-2 1-1 2-1-2-2-1z M5 9l.6 1.4L7 11l-1.4.6L5 13l-.6-1.4L3 11l1.4-.6z',
  plus: 'M12 5v14 M5 12h14', trash: 'M5 7h14 M9 7V4h6v3 M7 7l1 13h8l1-13',
  scissors: 'M6 6a2.5 2.5 0 1 0 0 .01 M6 18a2.5 2.5 0 1 0 0 .01 M8 8l12 10 M8 16L20 6',
  undo: 'M9 14L4 9l5-5 M4 9h10a6 6 0 0 1 0 12h-4', redo: 'M15 14l5-5-5-5 M20 9H10a6 6 0 0 0 0 12h4',
  cursor: 'M5 3l14 8-6 2-3 6z', magnet: 'M6 3v8a6 6 0 0 0 12 0V3 M6 7h4 M14 7h4',
  zoomin: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14z M20 20l-4-4 M8.5 11h5 M11 8.5v5', zoomout: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14z M20 20l-4-4 M8.5 11h5',
  lock: 'M6 11h12v9H6z M8 11V8a4 4 0 0 1 8 0v3', unlock: 'M6 11h12v9H6z M8 11V8a4 4 0 0 1 7.5-2',
  eye: 'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z',
  eyeoff: 'M3 3l18 18 M10.6 5.2A9.6 9.6 0 0 1 12 5c6 0 10 7 10 7a17 17 0 0 1-3.2 3.9 M6.3 6.3A17 17 0 0 0 2 12s4 7 10 7c1.6 0 3-.4 4.3-1',
  vol: 'M4 9v6h4l5 4V5L8 9z M16 9a4 4 0 0 1 0 6 M19 6a8 8 0 0 1 0 12', volmute: 'M4 9v6h4l5 4V5L8 9z M17 9l5 6 M22 9l-5 6',
  copy: 'M8 8h12v12H8z M16 8V4H4v12h4', x: 'M6 6l12 12 M18 6L6 18',
  mic: 'M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3z M6 11a6 6 0 0 0 12 0 M12 17v4', record: 'M12 7a5 5 0 1 0 0 10 5 5 0 0 0 0-10z',
  rec: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z', check: 'M5 12l5 5 9-10', split: 'M12 3v18 M5 8l4 4-4 4 M19 8l-4 4 4 4', fit: 'M4 12h16 M8 8l-4 4 4 4 M16 8l4 4-4 4',
  ripple: 'M4 7h10 M4 12h16 M4 17h10 M17 4l3 3-3 3', yt: 'M3 7a3 3 0 0 1 3-3h12a3 3 0 0 1 3 3v10a3 3 0 0 1-3 3H6a3 3 0 0 1-3-3z M10 9l5 3-5 3z',
  folder: 'M3 6h6l2 2h10v11H3z', wave: 'M3 12h2 M7 8v8 M11 5v14 M15 9v6 M19 11v2', user: 'M12 4a4 4 0 1 0 0 8 4 4 0 0 0 0-8z M4 21a8 8 0 0 1 16 0',
  link: 'M10 13a5 5 0 0 0 7.1 0l2-2a5 5 0 0 0-7.1-7.1l-1.1 1.1 M14 11a5 5 0 0 0-7.1 0l-2 2a5 5 0 0 0 7.1 7.1l1.1-1.1',
  image: 'M4 5h16v14H4z M4 16l5-5 4 4 3-3 4 4 M9 9a1 1 0 1 0 0 .01', speed: 'M12 13l4-5 M4 18a9 9 0 1 1 16 0', bolt: 'M13 3L5 14h6l-1 7 8-11h-6z',
  crop: 'M7 3v14h14 M3 7h14v14', file: 'M6 3h8l4 4v14H6z M14 3v4h4', clock: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z M12 7v5l3 2',
  film2: 'M3 6h18v12H3z M7 6v12 M17 6v12',
  bell: 'M6 16V11a6 6 0 0 1 12 0v5l2 2H4z M10 20a2 2 0 0 0 4 0',
  chat: 'M4 5h16v11H9l-5 4z M8 9h8 M8 12h5', send: 'M4 12l16-8-6 16-2-6z M12 14l8-10',
  pencil: 'M4 20h4L19 9l-4-4L4 16z M14 6l4 4',
  fullscreen: 'M4 9V4h5 M20 9V4h-5 M4 15v5h5 M20 15v5h-5', 'fullscreen-exit': 'M9 4v5H4 M15 4v5h5 M9 20v-5H4 M15 20v-5h5',
};
// `rec` is a ring with a filled dot inside.
const svg = name => `<svg viewBox="0 0 24 24"><path d="${ICONS[name] || ''}"${name === 'play' ? ' fill="currentColor"' : ''}/>${name === 'rec' ? '<circle cx="12" cy="12" r="5" fill="currentColor"/>' : ''}</svg>`;
export function icon(name) {
  const i = document.createElement('i');
  i.dataset.i = name;
  i.innerHTML = svg(name);
  return i;
}
export function hydrate(root = document) {
  root.querySelectorAll('i[data-i]').forEach(i => { if (!i.firstChild) i.innerHTML = svg(i.dataset.i); });
}

export function fmtDur(t) {
  t = Math.max(0, t || 0);
  const m = Math.floor(t / 60), s = Math.floor(t % 60);
  return m >= 60 ? `${Math.floor(m / 60)}:${String(m % 60).padStart(2, '0')}:${String(s).padStart(2, '0')}` : `${m}:${String(s).padStart(2, '0')}`;
}
export function fmtTC(t, fps = 30) {
  t = Math.max(0, t || 0);
  const f = Math.floor((t % 1) * fps), s = Math.floor(t) % 60, m = Math.floor(t / 60) % 60, hh = Math.floor(t / 3600);
  const p = n => String(n).padStart(2, '0');
  return `${p(hh)}:${p(m)}:${p(s)}:${p(f)}`;
}
export const fmtSize = b => b > 1e9 ? (b / 1e9).toFixed(2) + ' GB' : b > 1e6 ? (b / 1e6).toFixed(1) + ' MB' : Math.round(b / 1e3) + ' KB';

export function toast(msg, kind = '', ms = 3200) {
  const el = h('div', { class: 'toast ' + kind }, msg);
  document.getElementById('toast-root').append(el);
  setTimeout(() => el.remove(), kind === 'err' ? Math.max(ms, 6000) : ms);
}

export function modal({ title, body, actions = [], wide = false, onClose } = {}) {
  const root = document.getElementById('modal-root');
  const opener = document.activeElement;
  let closed = false;
  const close = () => {
    if (closed) return; closed = true;
    mask.remove(); onClose && onClose(); document.removeEventListener('keydown', esc, true);
    if (opener && opener.isConnected && opener.focus) opener.focus();  // give focus back to what opened the dialog
  };
  const FOCUSABLE = 'button:not([disabled]),input:not([disabled]):not([type=hidden]),select,textarea,a[href],[tabindex="0"]';
  const esc = e => {
    if (root.lastElementChild !== mask) return;  // only the top dialog reacts
    if (e.key === 'Escape' && e.target.closest && e.target.closest('[data-own-escape]')) return;  // an inline editor cancels itself
    if (e.key === 'Escape') { e.stopPropagation(); close(); return; }
    if (e.key === 'Tab') {  // keep keyboard focus inside the dialog
      const items = [...m.querySelectorAll(FOCUSABLE)].filter(x => x.offsetParent !== null);
      if (!items.length) return;
      const first = items[0], last = items[items.length - 1];
      if (e.shiftKey && (document.activeElement === first || !m.contains(document.activeElement))) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && (document.activeElement === last || !m.contains(document.activeElement))) { e.preventDefault(); first.focus(); }
    }
  };
  const m = h('div', { class: 'modal' + (wide ? ' wide' : ''), role: 'dialog', 'aria-modal': 'true', 'aria-label': title || 'Diálogo' },
    h('div', { class: 'mh' }, h('h3', {}, title || ''), h('button', { class: 'x', title: 'Cerrar', 'aria-label': 'Cerrar', onClick: close }, icon('x'))),
    h('div', { class: 'mb' }, body),
    actions.length ? h('div', { class: 'mf' }, actions.map(a => h('button', {
      class: 'btn' + (a.primary ? ' pri' : ''), onClick: async e => { const r = a.onClick ? await a.onClick(e, close) : undefined; if (r !== false && !a.keepOpen) close(); }
    }, a.label))) : null);
  const mask = h('div', { class: 'mask', onMousedown: e => { if (e.target === mask) close(); } }, m);
  root.append(mask);
  document.addEventListener('keydown', esc, true);
  hydrate(mask);
  // Initial focus: a field if there is one, else the primary action (callers may already have focused something).
  setTimeout(() => {
    if (closed || m.contains(document.activeElement)) return;
    const target = m.querySelector('.mb input:not([type=hidden]),.mb select,.mb textarea') || m.querySelector('.mf .pri') || m.querySelector(FOCUSABLE);
    target && target.focus();
  });
  return { close, el: m };
}

export function confirmBox(title, text, okLabel = 'Aceptar') {
  return new Promise(res => {
    let done = false;
    modal({ title, body: h('p', { style: { margin: 0, lineHeight: 1.5 } }, text),
      actions: [{ label: 'Cancelar', onClick: () => { done = true; res(false); } }, { label: okLabel, primary: true, onClick: () => { done = true; res(true); } }],
      onClose: () => { if (!done) res(false); } });
  });
}

// Label bound to the first form control inside ctl (screen readers announce it; clicking focuses the control).
export function labelFor(text, ctl) {
  const input = ctl && (ctl.matches && ctl.matches('input,select,textarea') ? ctl : ctl.querySelector && ctl.querySelector('input,select,textarea'));
  const label = h('label', {}, text);
  if (input) { if (!input.id) input.id = 'f-' + uid(); label.htmlFor = input.id; }
  return label;
}

// --- panel de tareas en segundo plano ---
let tasksEl;
export function task(label) {
  if (!tasksEl) {
    tasksEl = h('div', { style: { position: 'fixed', left: '12px', bottom: '12px', zIndex: 1500, display: 'flex', flexDirection: 'column', gap: '8px', width: '300px' } });
    document.body.append(tasksEl);
  }
  const bar = h('div'), msg = h('div', { class: 'small muted' }, 'En cola…');
  const el = h('div', { class: 'toast', style: { width: '100%' } }, h('div', { style: { marginBottom: '6px' } }, label), h('div', { class: 'prog' }, bar), msg);
  tasksEl.append(el);
  return {
    update(p, m) { if (p != null) bar.style.width = Math.min(100, p) + '%'; if (m) msg.textContent = m; },
    cancelable(onCancel) {
      const b = h('button', { class: 'btn sm', style: { marginTop: '6px' }, onClick: () => { b.disabled = true; msg.textContent = 'Cancelando…'; onCancel(); } }, 'Cancelar');
      el.append(b);
    },
    done() { el.remove(); },
  };
}
