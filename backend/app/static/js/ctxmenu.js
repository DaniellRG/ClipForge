// Accessible context menu (role=menu) and the two timeline menus built on it.
import { clipById, trackById, change } from './store.js';
import { h } from './util.js';
import { CLIP_COMMANDS, clipboardKind, pasteClipboard, addTextAt, toggleTrackFlag, runClipCommand } from './actions.js';

let current = null;

export function closeMenu() { if (current) current.close(); }

// items: { label, key?, run?, why? (reason it is unavailable), danger? } or { separator: true }.
// Returns { close, el }. Focus goes to the first enabled item and back to `focusBack()` (or the previous element) on close.
export function openMenu(items, { x = 0, y = 0, focusBack } = {}) {
  closeMenu();
  const opener = document.activeElement;
  let closed = false;
  const nodes = [];
  const menu = h('div', { class: 'ctx-menu', role: 'menu', tabindex: -1 });
  for (const it of items) {
    if (it.separator) { menu.append(h('div', { class: 'ctx-sep', role: 'separator' })); continue; }
    const disabled = !!it.why;
    const btn = h('button', { class: 'ctx-item' + (it.danger ? ' danger' : ''), role: 'menuitem', type: 'button', tabindex: -1,
      'aria-disabled': disabled ? 'true' : null, title: disabled ? it.why : null,
      'aria-label': disabled ? `${it.label} (no disponible: ${it.why})` : null },
      h('span', { class: 'ctx-label' }, it.label), it.key ? h('span', { class: 'ctx-key' }, it.key) : null);
    btn.addEventListener('click', e => { e.stopPropagation(); if (!disabled) activate(it); });
    btn.addEventListener('mousemove', () => { if (document.activeElement !== btn) btn.focus(); });
    nodes.push({ btn, disabled });
    menu.append(btn);
  }
  const close = (restoreFocus = true) => {
    if (closed) return; closed = true; current = null;
    document.removeEventListener('pointerdown', outside, true);
    window.removeEventListener('resize', onResize); window.removeEventListener('blur', onResize);
    document.removeEventListener('wheel', onWheel, true);
    menu.remove();
    if (restoreFocus) {
      const back = (focusBack && focusBack()) || opener;
      if (back && back.isConnected && back.focus) back.focus();
    }
  };
  const activate = it => { close(false); const r = it.run && it.run(); if (r && r.catch) r.catch(() => {}); const back = (focusBack && focusBack()) || opener; if (back && back.isConnected && back.focus) back.focus(); };
  const outside = e => { if (!menu.contains(e.target)) close(false); };
  const onResize = () => close(false);
  const onWheel = e => { if (!menu.contains(e.target)) close(false); };   // scrolling the timeline moves what the menu belongs to
  const focusAt = i => { if (nodes.length) nodes[(i + nodes.length) % nodes.length].btn.focus(); };
  menu.addEventListener('keydown', e => {
    const i = nodes.findIndex(n => n.btn === document.activeElement);
    const handled = () => { e.preventDefault(); e.stopPropagation(); };
    if (e.key === 'ArrowDown') { handled(); focusAt(i + 1); }
    else if (e.key === 'ArrowUp') { handled(); focusAt(i < 0 ? -1 : i - 1); }
    else if (e.key === 'Home') { handled(); focusAt(0); }
    else if (e.key === 'End') { handled(); focusAt(-1); }
    else if (e.key === 'Escape') { handled(); close(); }
    else if (e.key === 'Tab') { handled(); close(); }
    else if (e.key === 'Enter' || e.key === ' ') { handled(); const it = items.filter(x => !x.separator)[i]; if (it && !it.why) activate(it); }
    else e.stopPropagation();                      // keep editor shortcuts (S, Q, arrows...) from firing behind the menu
  });
  menu.addEventListener('contextmenu', e => e.preventDefault());
  document.body.append(menu);
  // Place inside the viewport: flip left/up when the pointer is near the right/bottom edge.
  const r = menu.getBoundingClientRect(), margin = 8;
  const left = Math.max(margin, Math.min(x, window.innerWidth - r.width - margin));
  const top = Math.max(margin, Math.min(y, window.innerHeight - r.height - margin));
  menu.style.left = left + 'px'; menu.style.top = top + 'px';
  document.addEventListener('pointerdown', outside, true);
  window.addEventListener('resize', onResize); window.addEventListener('blur', onResize);
  document.addEventListener('wheel', onWheel, true);
  const first = nodes.findIndex(n => !n.disabled);
  focusAt(first < 0 ? 0 : first);
  current = { close, el: menu };
  return current;
}

// ---------- timeline menus ----------
// Flip commands live here (not in actions.js CLIP_COMMANDS): same shape, one undo step each.
const flipCommand = (key, label) => ({
  label, key: '',
  why: c => !['video', 'image'].includes(c.type) ? 'Solo para video e imágenes.' : (trackById(c.track) || {}).locked ? 'La pista está bloqueada.' : null,
  run: c => change(p => { const k = p.clips.find(x => x.id === c.id); if (k) { if (k[key] === true) delete k[key]; else k[key] = true; } }),
});
const LOCAL_COMMANDS = { flipH: flipCommand('flipH', 'Voltear horizontal'), flipV: flipCommand('flipV', 'Voltear vertical') };
const SECTIONS = [['copy', 'duplicate', 'paste'], ['split', 'trimLeft', 'trimRight', 'join', 'freeze'], ['fit', 'fill', 'flipH', 'flipV', 'reverse', 'stabilize', 'detach', 'saveAudio', 'captions'], ['mute', 'lock', 'remove'], ['silences', 'retakes', 'pace']];

export function clipMenuItems(c) {
  const items = [];
  for (const group of SECTIONS) {
    if (items.length) items.push({ separator: true });
    for (const name of group) {
      const cmd = LOCAL_COMMANDS[name] || CLIP_COMMANDS[name];
      items.push({ label: typeof cmd.label === 'function' ? cmd.label(c) : cmd.label, key: cmd.key, why: cmd.why(c), danger: name === 'remove',
        run: () => LOCAL_COMMANDS[name] ? cmd.run(clipById(c.id) || c) : runClipCommand(name, clipById(c.id) || c) });
    }
  }
  return items;
}

export function laneMenuItems(tr, t) {
  const locked = tr.locked ? 'La pista está bloqueada.' : null;
  const kind = clipboardKind();
  const pasteWhy = !kind ? 'No hay nada copiado.' : kind !== tr.kind ? 'Lo copiado no es de este tipo de pista.' : locked;
  return [
    { label: 'Pegar', key: 'Ctrl+V', why: pasteWhy, run: () => pasteClipboard({ t, trackId: tr.id }) },
    { label: 'Agregar texto aquí', why: tr.kind !== 'text' ? 'Solo en pistas de texto.' : locked, run: () => addTextAt(tr.id, t) },
    { separator: true },
    { label: tr.muted ? 'Activar sonido de la pista' : 'Silenciar pista', why: tr.kind === 'text' ? 'Las pistas de texto no tienen audio.' : null, run: () => toggleTrackFlag(tr.id, 'muted') },
    { label: tr.locked ? 'Desbloquear pista' : 'Bloquear pista', run: () => toggleTrackFlag(tr.id, 'locked') },
  ];
}

export function openClipMenu(id, { x, y, focusBack } = {}) {
  const c = clipById(id);
  if (!c) return null;
  return openMenu(clipMenuItems(c), { x, y, focusBack });
}
export function openLaneMenu(trackId, t, { x, y, focusBack } = {}) {
  const tr = trackById(trackId);
  return tr ? openMenu(laneMenuItems(tr, t), { x, y, focusBack }) : null;
}
