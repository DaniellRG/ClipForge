// Every keyboard shortcut of the editor in one table: the keydown handler, the command palette and the
// Help dialog all read it, so a shortcut shown anywhere is the one that works.
// combos use canonical names: modifiers in the order Ctrl, Alt, Shift, then the key ("Ctrl+Shift+F", "Space").
// `typing: true` keeps the shortcut active inside text fields (save, palette).

export const GROUPS = ['General', 'Grabación', 'Reproducción', 'Edición', 'Clip seleccionado', 'Línea de tiempo', 'Paneles'];

export const SHORTCUTS = [
  // General
  { id: 'save', combos: ['Ctrl+S'], label: 'Guardar proyecto', group: 'General', typing: true },
  { id: 'palette', combos: ['Ctrl+K'], label: 'Buscar o ejecutar comando', group: 'General', typing: true },
  { id: 'export', combos: ['Ctrl+E'], label: 'Exportar video', group: 'General' },
  { id: 'import', combos: ['Ctrl+I'], label: 'Importar medios', group: 'General' },
  { id: 'projects', combos: ['Ctrl+O'], label: 'Proyectos / nuevo proyecto', group: 'General' },
  { id: 'downloads', combos: ['Ctrl+Shift+E'], label: 'Videos exportados', group: 'General' },
  { id: 'jobs', combos: ['Ctrl+J'], label: 'Trabajos en segundo plano', group: 'General' },
  { id: 'settings', combos: ['Ctrl+,'], label: 'Ajustes', group: 'General' },
  { id: 'help', combos: ['F1', 'Shift+?'], label: 'Ayuda y atajos', group: 'General' },
  // Screen recording. Its hotkey is configurable and, on Windows, global: see setRecordShortcut.
  { id: 'record', combos: ['Ctrl+Alt+R'], label: 'Grabar pantalla (empezar o detener)', group: 'Grabación', typing: true, external: true },
  // Playback
  { id: 'play', combos: ['Space', 'K'], label: 'Reproducir / pausar', group: 'Reproducción' },
  { id: 'frameBack', combos: ['ArrowLeft'], label: 'Fotograma anterior', group: 'Reproducción' },
  { id: 'frameFwd', combos: ['ArrowRight'], label: 'Fotograma siguiente', group: 'Reproducción' },
  { id: 'secBack', combos: ['Shift+ArrowLeft'], label: 'Retroceder 1 segundo', group: 'Reproducción' },
  { id: 'secFwd', combos: ['Shift+ArrowRight'], label: 'Avanzar 1 segundo', group: 'Reproducción' },
  { id: 'jumpBack', combos: ['J'], label: 'Retroceder 5 segundos', group: 'Reproducción' },
  { id: 'jumpFwd', combos: ['L'], label: 'Avanzar 5 segundos', group: 'Reproducción' },
  { id: 'prevEdit', combos: ['ArrowUp'], label: 'Ir al corte anterior', group: 'Reproducción' },
  { id: 'nextEdit', combos: ['ArrowDown'], label: 'Ir al corte siguiente', group: 'Reproducción' },
  { id: 'start', combos: ['Home'], label: 'Ir al inicio', group: 'Reproducción' },
  { id: 'end', combos: ['End'], label: 'Ir al final', group: 'Reproducción' },
  { id: 'fullscreen', combos: ['Shift+F'], label: 'Vista previa en pantalla completa', group: 'Reproducción' },
  { id: 'guides', combos: ['G'], label: 'Mostrar u ocultar guías', group: 'Reproducción' },
  // Editing
  { id: 'undo', combos: ['Ctrl+Z'], label: 'Deshacer', group: 'Edición' },
  { id: 'redo', combos: ['Ctrl+Shift+Z', 'Ctrl+Y'], label: 'Rehacer', group: 'Edición' },
  { id: 'selectAll', combos: ['Ctrl+A'], label: 'Seleccionar todo', group: 'Edición' },
  { id: 'deselect', combos: ['Escape'], label: 'Quitar la selección', group: 'Edición' },
  { id: 'split', combos: ['S', 'Ctrl+B'], label: 'Dividir en el cursor', group: 'Edición' },
  { id: 'delete', combos: ['Delete', 'Backspace'], label: 'Eliminar', group: 'Edición' },
  { id: 'rippleDelete', combos: ['Shift+Delete', 'Shift+Backspace'], label: 'Eliminar cerrando el hueco', group: 'Edición' },
  { id: 'captions', combos: ['Ctrl+Shift+C'], label: 'Subtítulos automáticos', group: 'Edición' },
  // Selected clip (CLIP_COMMANDS in actions.js)
  { id: 'clip:copy', combos: ['Ctrl+C'], label: 'Copiar', group: 'Clip seleccionado' },
  { id: 'clip:paste', combos: ['Ctrl+V'], label: 'Pegar', group: 'Clip seleccionado' },
  { id: 'clip:duplicate', combos: ['Ctrl+D'], label: 'Duplicar', group: 'Clip seleccionado' },
  { id: 'clip:trimLeft', combos: ['Q'], label: 'Cortar a la izquierda del cabezal', group: 'Clip seleccionado' },
  { id: 'clip:trimRight', combos: ['W'], label: 'Cortar a la derecha del cabezal', group: 'Clip seleccionado' },
  { id: 'clip:join', combos: ['E'], label: 'Unir con el siguiente', group: 'Clip seleccionado' },
  { id: 'clip:freeze', combos: ['F'], label: 'Congelar fotograma', group: 'Clip seleccionado' },
  { id: 'clip:mute', combos: ['M'], label: 'Silenciar / activar sonido', group: 'Clip seleccionado' },
  { id: 'clip:detach', combos: ['Ctrl+Shift+D'], label: 'Separar audio', group: 'Clip seleccionado' },
  { id: 'clip:fit', combos: ['Alt+F'], label: 'Ajustar / rellenar cuadro', group: 'Clip seleccionado' },
  { id: 'clip:reverse', combos: ['Ctrl+R'], label: 'Reproducir al revés', group: 'Clip seleccionado' },
  { id: 'clip:lock', combos: ['Ctrl+L'], label: 'Bloquear / desbloquear pista', group: 'Clip seleccionado' },
  // Timeline
  { id: 'zoomIn', combos: ['+', '='], label: 'Acercar línea de tiempo', group: 'Línea de tiempo' },
  { id: 'zoomOut', combos: ['-'], label: 'Alejar línea de tiempo', group: 'Línea de tiempo' },
  { id: 'zoomFit', combos: ['Ctrl+0'], label: 'Ver toda la línea de tiempo', group: 'Línea de tiempo' },
  { id: 'snap', combos: ['N'], label: 'Imán (pegar a bordes)', group: 'Línea de tiempo' },
  { id: 'ripple', combos: ['R'], label: 'Modo eliminar cerrando hueco', group: 'Línea de tiempo' },
  // Panels (Alt+1…0 follow the left rail)
  ...[['media', 'Medios'], ['text', 'Texto'], ['subs', 'Subtítulos'], ['ai', 'IA'], ['shapes', 'Formas'], ['stickers', 'Stickers'],
    ['scenes', 'Escenas'], ['fx', 'Filtros'], ['vfx', 'Efectos'], ['tpl', 'Plantillas']]
    .map(([tab, name], i) => ({ id: 'tab:' + tab, combos: ['Alt+' + ((i + 1) % 10)], label: 'Panel ' + name, group: 'Paneles' })),
];

const KEY_NAMES = { ' ': 'Space', Spacebar: 'Space', Esc: 'Escape', Del: 'Delete', Left: 'ArrowLeft', Right: 'ArrowRight', Up: 'ArrowUp', Down: 'ArrowDown' };

// The canonical combo of a keyboard event, e.g. "Ctrl+Shift+Z". Shift is dropped for printed symbols that
// need it on some layouts ("+", "?"), except where the table names it ("Shift+?").
export function comboOf(e) {
  let key = KEY_NAMES[e.key] || e.key || '';
  if (key.length === 1) key = key.toUpperCase();
  // Alt+digit: use the physical digit so layouts that print other characters with Alt still work.
  if (e.altKey && /^Digit\d$/.test(e.code || '')) key = e.code.slice(5);
  const mods = [];
  if (e.ctrlKey || e.metaKey) mods.push('Ctrl');
  if (e.altKey) mods.push('Alt');
  if (e.shiftKey && !(key.length === 1 && !/[A-Z0-9]/.test(key) && key !== '?')) mods.push('Shift');
  return [...mods, key].join('+');
}

const BY_COMBO = new Map();
for (const s of SHORTCUTS) for (const c of s.external ? [] : s.combos) {
  if (BY_COMBO.has(c)) throw new Error(`Shortcut ${c} is assigned twice`);
  BY_COMBO.set(c, s);
}

// The recording hotkey comes from the settings. `inPage` is true only for the browser fallback: on Windows the
// backend registers it globally, so dispatching it here too would toggle twice. An `external` entry is listed
// in Help but never dispatched. A combo already taken by another shortcut is never stolen.
export function setRecordShortcut(combo, inPage) {
  const s = shortcutById('record');
  if (BY_COMBO.get(s.combos[0]) === s) BY_COMBO.delete(s.combos[0]);
  s.combos = [combo];
  s.external = !inPage;
  if (inPage && !BY_COMBO.has(combo)) BY_COMBO.set(combo, s);
}

// The shortcut a key event triggers, or null. Inside text fields only `typing` shortcuts count.
export function findShortcut(e, { typing = false } = {}) {
  const s = BY_COMBO.get(comboOf(e)) || null;
  return s && (!typing || s.typing) ? s : null;
}

export function shortcutById(id) { return SHORTCUTS.find(s => s.id === id) || null; }

// Human label of a combo for Spanish keyboards and tooltips: "Ctrl+Shift+Z", "Espacio", "←".
const PRETTY = { Space: 'Espacio', ArrowLeft: '←', ArrowRight: '→', ArrowUp: '↑', ArrowDown: '↓', Delete: 'Supr', Backspace: 'Retroceso', Escape: 'Esc', Home: 'Inicio', End: 'Fin' };
export function prettyCombo(combo) {
  if (combo === '+') return '+';
  return combo.split('+').map(p => PRETTY[p] || p).join('+');
}

export function keyLabel(id) {
  const s = shortcutById(id);
  return s ? prettyCombo(s.combos[0]) : '';
}

// Rows for the Help dialog, grouped in GROUPS order: [{ group, items: [{ keys: ['Ctrl+Z'], label }] }].
export function helpRows() {
  return GROUPS.map(group => ({ group, items: SHORTCUTS.filter(s => s.group === group).map(s => ({ keys: s.combos.map(prettyCombo), label: s.label })) }));
}
